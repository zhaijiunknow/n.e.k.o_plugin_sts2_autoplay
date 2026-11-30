"""Audience voting adapter: SDK event feed -> current mod candidate -> guarded execution."""
from __future__ import annotations

import asyncio
from time import time

from .livestream_votes import candidates
from .policy_client import POLICY_REGISTRY_ENTRY


class ServiceVotesMixin:
    async def _vote_feed(self, since: int = -1) -> dict:
        if self._plugin_calls is None:
            raise RuntimeError("no plugin RPC")
        result = await asyncio.wait_for(self._plugin_calls.call_entry_json(
            "neko_live:get_sts2_vote_events", {"since": since}, timeout=2), timeout=2.5)
        value = getattr(result, "value", None)
        if (not isinstance(value, dict) or value.get("available") is not True
                or value.get("protocol") != 1 or not isinstance(value.get("session"), str)
                or not value["session"] or type(value.get("cursor")) is not int
                or value["cursor"] < 0):
            raise RuntimeError("bridge unavailable")
        return value

    async def _livestream_vote_step(self, snapshot: dict, operation: dict, *, held: bool) -> tuple[dict, bool]:
        live = self._livestream
        vote = live.votes
        if not live.vote_enabled or not live.key:
            return operation, False
        client = self._require_client()
        key = live.key

        def cancelled() -> bool:
            return (self._livestream is not live or live.key != key or live.votes is not vote
                    or self._client is not client or self._state.standby
                    or self._state.autoplay_state != "running"
                    or self._should_hold_for_orders(self._state.snapshot)
                    or live.scene_key(self._state.snapshot) != key)

        try:
            if not vote.key:
                vote.key = key  # One attempt per scene, not one RPC per tick when offline.
                decision = await asyncio.wait_for(client.get_policy_decision(), timeout=2)
                if cancelled():
                    return operation, True
                if not candidates(decision):
                    vote.fail("当前界面没有可安全投票的多个选项（或词表未就绪）")
                    return operation, False
                if decision.get("multiplayer") and decision.get("decision_kind") == "MAP" and self._map_policy != "auto":
                    vote.fail("地图遵循主机的等待／跟随设置")
                    return operation, False
                feed = await self._vote_feed()
                if cancelled():
                    return operation, True
                seconds = live.deadline - live.clock()
                if seconds <= 2:
                    vote.fail("本轮剩余时间不足")
                    return operation, False
                vote.open(key=key, decision=decision, feed=feed, instance=id(client), now=time(), seconds=seconds)
                # Trusted template only; no audience text reaches speech or action tools.
                self._push_proactive_to_host(
                    "【尖塔投票】用一句话提醒观众：在 STS2 功能页查看选项，发送“投票 "
                    + vote.token + " 编号”。一人一票；无人投票或平票由 AI 决定。"
                    "不要调用游戏操作工具；不要逐项念选项，不要转述观众聊天。",
                    kind="livestream_vote", priority=4)
            elif not vote.failed and not vote.finished:
                vote.ingest(await self._vote_feed(vote.cursor))
                if cancelled():
                    return operation, True
            if not held and not vote.failed and not vote.finished:
                # Rebuild the seam immediately before execution. policy_act also checks its command in the mod.
                decision = await asyncio.wait_for(client.get_policy_decision(), timeout=2)
                if cancelled():
                    return operation, True
                chosen = vote.finish(decision, id(client))
                if vote.failed:
                    live.reset()
                    self._state.force_replan_requested = True
                    return operation, True
                if chosen is not None:
                    current = self._state.snapshot
                    registry = list(current.get("action_registry") or [])
                    if not any(row.get("type") == "policy_act" for row in registry):
                        current["action_registry"] = [*registry, dict(POLICY_REGISTRY_ENTRY)]
                    operation = chosen
        except Exception:
            vote.fail("弹幕桥接未安装、未连接或响应超时")
            if cancelled():
                return operation, True
        return operation, False
