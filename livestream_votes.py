"""Bounded, scene-scoped audience votes. Chat never supplies executable arguments."""
from __future__ import annotations

import re
import secrets
from collections import Counter
from typing import Any

COMMAND = re.compile(r"^投票 ([A-F0-9]{8}) ([1-9][0-9]?)$")
ALLOWED = frozenset({
    "choose_map_node", "choose_event_option", "choose_rest_option", "choose_reward_card",
    "policy_reward_alternative", "policy_leave_rewards", "claim_reward", "select_deck_card",
    "confirm_selection", "policy_skip_choice", "buy_card", "buy_relic", "buy_potion",
    "remove_card_at_shop", "close_shop_inventory", "choose_treasure_relic",
})


def candidates(decision: Any) -> list[dict[str, Any]]:
    if not isinstance(decision, dict) or decision.get("available") is not True:
        return []
    if not isinstance(decision.get("decision_id"), str) or not decision["decision_id"]:
        return []
    if decision.get("decision_kind") == "COMBAT" or decision.get("forced_index") is not None:
        return []
    rows = decision.get("candidates")
    if not isinstance(rows, list) or not 2 <= len(rows) <= 40:
        return []
    result = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or row.get("index") != index:
            return []
        if row.get("executable") is True and row.get("action") in ALLOWED:
            result.append({"index": index, "label": str(row.get("label") or row["action"])[:120],
                           "action": row["action"]})
    return result if len(result) >= 2 else []


class VoteRound:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.key = ""
        self.token = ""
        self.session = ""
        self.cursor = 0
        self.rows: list[dict[str, Any]] = []
        self.voters: dict[str, int] = {}
        self.started = self.ends = 0.0
        self.decision_id = ""
        self.instance = 0
        self.reason = "等待可投票的非战斗选择"
        self.failed = False
        self.finished = False

    def fail(self, reason: str) -> None:
        self.failed = True
        self.voters.clear()
        self.reason = reason + "；本轮交回 AI"

    def open(self, *, key: str, decision: dict, feed: dict, instance: int, now: float, seconds: float) -> None:
        self.reset()
        self.key, self.instance = key, instance
        self.rows = candidates(decision)
        self.decision_id = decision.get("decision_id", "")
        self.session, self.cursor = feed["session"], feed["cursor"]
        self.token = secrets.token_hex(4).upper()
        self.started, self.ends = now, now + seconds
        self.reason = "投票中（一人一票，以首次有效票为准）"

    def ingest(self, feed: dict) -> None:
        if self.failed or self.finished:
            return
        if (feed.get("available") is not True or feed.get("session") != self.session
                or feed.get("gap") is not False or type(feed.get("cursor")) is not int
                or feed["cursor"] < self.cursor):
            self.fail("弹幕连接、场次或游标已变化")
            return
        events = feed.get("events")
        if not isinstance(events, list) or len(events) > 4096:
            self.fail("弹幕响应无效")
            return
        previous = self.cursor
        for event in events:
            if (not isinstance(event, dict) or type(event.get("seq")) is not int
                    or not previous + 1 == event["seq"] <= feed["cursor"]):
                self.fail("弹幕顺序无效")
                return
            previous = event["seq"]
            voter, text, received = event.get("voter"), event.get("text"), event.get("received_at")
            if (not isinstance(voter, str) or not 1 <= len(voter) <= 128 or not isinstance(text, str)
                    or type(received) not in (int, float) or not self.started <= received <= self.ends):
                continue
            match = COMMAND.fullmatch(text)
            if not match or match[1] != self.token or voter in self.voters:
                continue
            option = int(match[2]) - 1
            if 0 <= option < len(self.rows):
                if len(self.voters) >= 10000:
                    self.fail("投票人数超过安全容量")
                    return
                self.voters[voter] = option
        if previous != feed["cursor"]:
            self.fail("弹幕流存在缺口")
            return
        self.cursor = feed["cursor"]

    def finish(self, decision: dict, instance: int) -> dict | None:
        self.finished = True
        if self.failed:
            return None
        if (instance != self.instance or decision.get("decision_id") != self.decision_id
                or candidates(decision) != self.rows):
            self.fail("游戏实例或候选项已变化")
            return None
        counts = Counter(self.voters.values())
        leaders = [i for i, n in counts.items() if n == max(counts.values())] if counts else []
        if len(leaders) != 1:
            self.reason = "无人投票或最高票并列；交回 AI"
            return None
        row = self.rows[leaders[0]]
        self.reason = "观众选择：" + row["label"]
        return {"action_type": "policy_act", "action_id": "policy_act", "category": "policy",
                "kwargs": {"option_index": row["index"], "command": self.decision_id},
                "source": "livestream_vote", "reason": self.reason, "confidence": 1.0,
                "_instance_client_id": instance, "_vote_token": self.token, "policy": {"action": row["action"], "label": row["label"]}}

    def status(self) -> dict:
        counts = Counter(self.voters.values())
        return {"active": bool(self.token and not self.failed and not self.finished),
                "token": self.token, "reason": self.reason, "total": len(self.voters),
                "options": [{"number": i + 1, "label": row["label"], "votes": counts[i]}
                            for i, row in enumerate(self.rows)]}
