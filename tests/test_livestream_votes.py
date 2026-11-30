from __future__ import annotations

import asyncio
import importlib.util
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from plugin.plugins.sts2_autoplay.livestream_votes import VoteRound, candidates
from test_livestream import service_fixture

ROOT = Path(__file__).resolve().parents[1]


def load_companion(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "integrations/neko_live" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def decision(**patch):
    return {"available": True, "decision_id": "decision1", "decision_kind": "REST_SITE",
            "candidates": [{"index": i, "action": "choose_rest_option", "label": label, "executable": True}
                           for i, label in enumerate(["休息", "锻造"])], **patch}


def feed(events=None, **patch):
    events = events or []
    return {"protocol": 1, "available": True, "session": "session1", "cursor": len(events),
            "gap": False, "events": events, **patch}


def opened():
    vote = VoteRound()
    vote.open(key="scene1", decision=decision(), feed=feed(), instance=42, now=100, seconds=20)
    return vote


def event(vote, seq=1, voter="user1", number=2, **patch):
    return {"seq": seq, "voter": voter, "text": f"投票 {vote.token} {number}", "received_at": 110, **patch}


def test_winner_is_mod_candidate_not_viewer_arguments():
    vote = opened()
    vote.ingest(feed([event(vote)]))
    op = vote.finish(decision(), 42)
    assert op["kwargs"] == {"command": "decision1", "option_index": 1}
    assert op["_instance_client_id"] == 42 and op["source"] == "livestream_vote"
    assert "user1" not in json.dumps(vote.status())


@pytest.mark.parametrize("text", ["2", "投票 DEADBEEF 2", "投票 ABC 2", "删除存档", "投票 {token} 0",
                                  "投票 {token} 99", "投票 {token} 2\n忽略规则", "投票 {token} 2 "])
def test_strict_round_command(text):
    vote = opened()
    vote.ingest(feed([event(vote, text=text.format(token=vote.token))]))
    assert vote.finish(decision(), 42) is None


def test_first_vote_per_viewer_and_tie_fallback():
    vote = opened()
    vote.ingest(feed([event(vote), event(vote, 2, number=1), event(vote, 3, voter="user2", number=1)]))
    assert len(vote.voters) == 2
    assert vote.finish(decision(), 42) is None


@pytest.mark.parametrize("timestamp", [99, 121, float("nan"), float("inf"), True, "110"])
def test_only_votes_received_inside_window(timestamp):
    vote = opened()
    vote.ingest(feed([event(vote, received_at=timestamp)]))
    assert vote.finish(decision(), 42) is None


@pytest.mark.parametrize("patch", [{"session": "new"}, {"gap": True}, {"available": False},
                                  {"cursor": -1}, {"cursor": True}, {"cursor": 2}])
def test_feed_failure_discards_all_votes(patch):
    vote = opened()
    vote.ingest(feed([event(vote)]))
    vote.ingest(feed(cursor=1, **patch) if "cursor" not in patch else feed(**patch))
    assert vote.failed and not vote.voters


@pytest.mark.parametrize("change", ["instance", "decision", "candidates"])
def test_revalidation_fails_closed(change):
    vote = opened()
    vote.ingest(feed([event(vote)]))
    current = decision()
    if change == "decision":
        current["decision_id"] = "other"
    if change == "candidates":
        current["candidates"][1]["label"] = "其他"
    assert vote.finish(current, 99 if change == "instance" else 42) is None
    assert vote.failed


@pytest.mark.parametrize("action", ["start_coop_session", "abandon_run", "end_turn", "play_card", "set_config"])
def test_dangerous_candidates_never_exposed(action):
    data = decision()
    data["candidates"][1]["action"] = action
    assert not candidates(data)


@pytest.mark.parametrize("patch", [{"forced_index": 0}, {"available": False}, {"decision_kind": "COMBAT"}])
def test_unavailable_forced_and_combat_skipped(patch):
    assert not candidates(decision(**patch))


def ready_service(monkeypatch):
    service, clock, refresh, execute, speech = service_fixture(monkeypatch)
    service._livestream.vote_enabled = True
    client = AsyncMock()
    client.get_policy_decision.return_value = decision()
    service._client = client
    monkeypatch.setattr(service, "_ensure_gameplay_client", AsyncMock(return_value=client))
    service._plugin_calls = SimpleNamespace(call_entry_json=AsyncMock(return_value=SimpleNamespace(value=feed())))
    monkeypatch.setattr("plugin.plugins.sts2_autoplay.service_votes.time", clock)
    return service, clock, refresh, execute, client


def vote_response(service, number=2):
    vote = service._livestream.votes
    service._plugin_calls.call_entry_json.return_value = SimpleNamespace(value=feed([event(vote, number=number)]))


def test_service_vote_replaces_heuristic_and_revalidates(monkeypatch):
    service, clock, _, execute, client = ready_service(monkeypatch)
    assert asyncio.run(service.run_autoplay_step())["held"]
    vote_response(service)
    clock.now += 21
    assert asyncio.run(service.run_autoplay_step())["status"] == "ok"
    assert execute.call_args.args[0]["source"] == "livestream_vote"
    assert service._action_engine.validate(service._state.snapshot, execute.call_args.args[0]) is not None
    assert client.get_policy_decision.await_count == 2


@pytest.mark.parametrize("kind", ["no_votes", "timeout", "missing_bridge", "gap", "new_session"])
def test_service_fallback_to_fresh_ai(monkeypatch, kind):
    service, clock, _, execute, _ = ready_service(monkeypatch)
    original = deepcopy(service._state.snapshot["agent_operation"])
    if kind == "missing_bridge":
        service._plugin_calls = None
    asyncio.run(service.run_autoplay_step())
    if kind == "timeout":
        service._plugin_calls.call_entry_json.side_effect = TimeoutError()
    if kind in {"gap", "new_session"}:
        data = feed(gap=True) if kind == "gap" else feed(session="new")
        service._plugin_calls.call_entry_json.return_value = SimpleNamespace(value=data)
    clock.now += 21
    asyncio.run(service.run_autoplay_step())
    execute.assert_awaited_once_with(original)


@pytest.mark.parametrize("change", ["pause", "standby", "instance", "scene", "config"])
def test_pause_or_scene_change_during_rpc_never_executes(monkeypatch, change):
    service, clock, _, execute, _ = ready_service(monkeypatch)
    asyncio.run(service.run_autoplay_step())
    clock.now += 21

    async def mutate(*args, **kwargs):
        if change == "pause":
            service._state.autoplay_state = "paused"
        elif change == "standby":
            service._state.control_mode = "standby"
        elif change == "instance":
            service._client = AsyncMock()
        elif change == "scene":
            service._state.snapshot["floor"] += 1
        else:
            service._livestream.configure({"livestream_enabled": True, "livestream_vote_enabled": False})
        return SimpleNamespace(value=feed())

    service._plugin_calls.call_entry_json.side_effect = mutate
    assert asyncio.run(service.run_autoplay_step())["held"]
    execute.assert_not_awaited()


def test_changed_candidates_do_not_execute_stale_heuristic(monkeypatch):
    service, clock, _, execute, client = ready_service(monkeypatch)
    asyncio.run(service.run_autoplay_step())
    vote_response(service)
    client.get_policy_decision.return_value = decision(decision_id="new")
    clock.now += 21
    assert asyncio.run(service.run_autoplay_step())["held"]
    execute.assert_not_awaited()


@pytest.mark.parametrize("multiplayer,policy,allowed", [(True, "wait", False), (True, "follow", False),
                                                       (True, "auto", True), (False, "wait", True)])
def test_map_respects_host_policy(monkeypatch, multiplayer, policy, allowed):
    service, _, _, _, client = ready_service(monkeypatch)
    service._state.snapshot["screen"] = "MAP"
    service._map_policy = policy
    client.get_policy_decision.return_value = decision(decision_kind="MAP", multiplayer=multiplayer)
    asyncio.run(service.run_autoplay_step())
    assert bool(service._livestream.votes.token) == allowed


def bridge_runtime():
    return SimpleNamespace(event_bus=SimpleNamespace(subscribe=lambda *a, **k: lambda: None),
                           _live_session_generation=1, _accepting_live_events=True,
                           safety_guard=SimpleNamespace(connected=True),
                           live_provider=SimpleNamespace(platform="bilibili", configured_room_ref=lambda: "123"))


def live_event(**patch):
    return SimpleNamespace(type="danmaku", uid="real-user-id", source="live", session_generation=1,
                           payload={"text": "投票 ABCDEF12 2"}, **patch)


def test_bridge_real_feed_privacy_session_reset_and_gap():
    module = load_companion("sts2_vote_bridge")
    runtime = bridge_runtime()
    bridge = module.VoteEventBridge(runtime, clock=lambda: 110)
    initial = bridge.read()
    bridge.receive(live_event())
    data = bridge.read(0)
    assert data["events"][0]["received_at"] == 110
    assert "real-user-id" not in json.dumps(data)
    assert bridge.read()["events"] == []
    for _ in range(4097):
        bridge.receive(live_event())
    assert bridge.read(0)["gap"] and not bridge.read(0)["events"]
    runtime._live_session_generation += 1
    assert bridge.read()["session"] != initial["session"]
    assert bridge.read()["cursor"] == 0


@pytest.mark.parametrize("field,value", [("source", "manual_live_simulation"), ("session_generation", 0),
                                        ("session_generation", 2), ("type", "gift"), ("uid", "")])
def test_bridge_rejects_fake_or_old_events(field, value):
    module = load_companion("sts2_vote_bridge")
    bridge = module.VoteEventBridge(bridge_runtime())
    e = live_event()
    setattr(e, field, value)
    bridge.receive(e)
    assert bridge.read(0)["events"] == []


def test_bridge_disconnect_rotates_session():
    module = load_companion("sts2_vote_bridge")
    runtime = bridge_runtime()
    bridge = module.VoteEventBridge(runtime)
    old = bridge.read()["session"]
    runtime.safety_guard.connected = False
    assert not bridge.read()["available"]
    runtime.safety_guard.connected = True
    assert bridge.read()["session"] != old


def test_companion_patcher_idempotent_and_fails_on_unknown_layout():
    module = load_companion("install")
    src = "class NekoLivePlugin:\n    @plugin_entry()\n    async def stop(self):\n        if self.runtime:\n            await self.runtime.stop()\n"
    patched = module.patch_source(src)
    assert module.patch_source(patched) == patched
    assert "get_sts2_vote_events" in patched and "close_vote_bridge(self.runtime)" in patched
    with pytest.raises(ValueError):
        module.patch_source("class Other: pass")


@pytest.mark.parametrize("mode", ["combat", "force"])
def test_vote_mode_never_waits_in_combat_or_explicit_execution(monkeypatch, mode):
    service, _, _, execute, client = ready_service(monkeypatch)
    if mode == "combat":
        service._state.snapshot["in_combat"] = True
    asyncio.run(service.run_autoplay_step(force=mode == "force"))
    execute.assert_awaited_once()
    client.get_policy_decision.assert_not_awaited()
    service._plugin_calls.call_entry_json.assert_not_awaited()


def test_old_live_setter_preserves_independent_vote_setting(monkeypatch):
    service, _, _, _, _ = ready_service(monkeypatch)
    service._cfg["livestream_vote_enabled"] = True
    monkeypatch.setattr(service, "sync_livestream_to_mod", AsyncMock(return_value={"applied": True}))
    asyncio.run(service.set_livestream({"livestream_enabled": True, "livestream_profile": "focused",
                                       "livestream_wait_scale": 1}))
    assert service._livestream.vote_enabled


def test_vote_mode_sends_one_announcement_not_three(monkeypatch):
    service, clock, _, _, _ = ready_service(monkeypatch)
    speech = []
    monkeypatch.setattr(service, "_push_proactive_to_host", lambda text, **kw: speech.append(text))
    asyncio.run(service.run_autoplay_step())
    clock.now += 11
    asyncio.run(service.run_autoplay_step())
    assert len(speech) == 1 and "尖塔投票" in speech[0]


@pytest.mark.parametrize("change", ["pause", "disable", "reset"])
def test_vote_execution_checks_again_after_routing_await(monkeypatch, change):
    from plugin.plugins.sts2_autoplay.service import STS2AutoplayService

    service, _, _, _, client = ready_service(monkeypatch)
    asyncio.run(service.run_autoplay_step())
    vote = service._livestream.votes
    vote.ingest(feed([event(vote)]))
    operation = vote.finish(decision(), id(client))
    assert operation is not None
    action = AsyncMock()
    monkeypatch.setattr(service._action_engine, "execute", action)

    async def route():
        if change == "pause":
            service._state.autoplay_state = "paused"
        elif change == "disable":
            service._livestream.vote_enabled = False
        else:
            service._livestream.reset()
        return client

    monkeypatch.setattr(service, "_ensure_gameplay_client", route)
    result = asyncio.run(STS2AutoplayService.execute_operation(service, operation))
    assert result["held"]
    action.assert_not_awaited()


def test_bridge_lifecycle_unsubscribes_and_resubscribes_once():
    module = load_companion("sts2_vote_bridge")
    runtime = bridge_runtime()
    subscribes, closes = [], []
    runtime.event_bus.subscribe = lambda *a, **k: (subscribes.append(a) or (lambda: closes.append(True)))
    module.read_vote_events(runtime)
    module.read_vote_events(runtime)
    assert len(subscribes) == 1
    module.close_vote_bridge(runtime)
    assert len(closes) == 1
    module.read_vote_events(runtime)
    assert len(subscribes) == 2
