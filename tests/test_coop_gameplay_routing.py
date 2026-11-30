"""Co-op entry routing, reload discovery, and fail-closed gameplay dispatch."""
from __future__ import annotations

import asyncio

import pytest
from plugin.plugins.sts2_autoplay.transport_client import STS2TransportError
from test_instance_switch import FakeClient, _service


class GameplayClient(FakeClient):
    def __init__(self, *, multiplayer=False, net_type="Host", healthy=True, port=18081):
        super().__init__(config={"coop_client_port": port}, healthy=healthy)
        self.state = {"screen": "MAP", "multiplayer": {
            "is_multiplayer": multiplayer, "net_game_type": net_type,
        }}
        self.reads = 0
        self.actions_reads = 0

    async def get_state(self):
        self.reads += 1
        if not self.healthy:
            raise STS2TransportError("catgirl offline")
        return {"ok": True, "data": self.state}

    async def get_available_actions(self):
        self.actions_reads += 1
        # Stop tick before unrelated planning; the request destination is the assertion.
        raise STS2TransportError("actions probe")

    async def set_config(self, **fields):
        if not self.healthy:
            raise STS2TransportError("catgirl offline")
        return await super().set_config(**fields)


def setup_coop(*, multiplayer=True, healthy=True, port=18081):
    service = _service()
    host = GameplayClient(multiplayer=multiplayer, port=port)
    catgirl = GameplayClient(multiplayer=True, net_type="Client", healthy=healthy)
    service._client = service._host_client = host
    service._build_client = lambda url: catgirl
    return service, host, catgirl


@pytest.mark.parametrize("mode,mapped", [("program", "auto"), ("advise", "advise"), ("standby", "hold")])
def test_mode_entry_after_reload_only_writes_catgirl(mode, mapped):
    service, host, catgirl = setup_coop()
    result = asyncio.run(service.neko.set_control_mode(mode))
    assert result["mod_sync"] == {"applied": True, "mode": mapped}
    assert not host.config_writes
    assert {"coop_control_mode": mapped} in catgirl.config_writes
    assert service._client is catgirl


def test_standby_offline_stops_locally_without_falling_back():
    service, host, catgirl = setup_coop(healthy=False)
    result = asyncio.run(service.neko.set_standby(True))
    assert service._state.standby
    assert result["mod_sync"]["applied"] is False
    assert not host.config_writes
    assert service._client is catgirl
    for _ in range(5):
        asyncio.run(service._note_transport_failure())
    assert service._client is catgirl


def test_poll_discovers_ui_coop_before_getting_actions():
    service, host, catgirl = setup_coop()
    with pytest.raises(STS2TransportError, match="actions probe"):
        asyncio.run(service.refresh_state())
    assert host.reads == 1
    assert host.actions_reads == 0
    assert catgirl.reads == catgirl.actions_reads == 1


def test_missing_port_blocks_mode_sync_and_actions_on_host():
    service, host, _ = setup_coop(port=None)
    result = asyncio.run(service.set_control_mode("standby"))
    assert service._state.standby
    assert result["mod_sync"]["applied"] is False
    assert not host.config_writes
    with pytest.raises(STS2TransportError, match="未向主机"):
        asyncio.run(service.refresh_state())
    assert host.actions_reads == 0


def test_known_coop_retries_catgirl_even_if_host_has_returned_to_menu():
    service, host, catgirl = setup_coop(multiplayer=False)
    service._coop_gameplay_required = True
    assert asyncio.run(service._ensure_gameplay_client()) is catgirl
    assert host.reads == 0


def test_single_player_does_not_route_to_leftover_child():
    service, host, catgirl = setup_coop(multiplayer=False)
    service._catgirl_client = catgirl
    assert asyncio.run(service._ensure_gameplay_client()) is host
    assert not catgirl.config_writes


def test_directly_configured_joining_client_is_not_redirected():
    service, host, catgirl = setup_coop()
    host.state["multiplayer"]["net_game_type"] = "Client"
    assert asyncio.run(service._ensure_gameplay_client()) is host
    assert not catgirl.config_writes


def test_instance_change_discards_host_plan_before_dispatch():
    service, host, catgirl = setup_coop()
    service._state.snapshot = {"agent_operation": {"action_type": "end_turn"}}
    service._loop_runner._solver_plan_cached = {"old": "host"}
    service._state.solver_step_index = 4
    with pytest.raises(STS2TransportError, match="旧主机操作已丢弃"):
        asyncio.run(service.execute_operation({"action_type": "end_turn"}))
    assert service._state.snapshot == {}
    assert service._loop_runner._solver_plan_cached is None
    assert service._state.solver_step_index == 0
    assert service._client is catgirl
    assert not host.config_writes


@pytest.mark.parametrize("entry", ["start_autoplay", "resume_autoplay"])
def test_autoplay_entry_resolves_catgirl_before_starting(entry):
    service, host, catgirl = setup_coop()
    def start():
        assert service._client is catgirl
        return {"status": "ok"}
    setattr(service, entry, start)
    assert asyncio.run(getattr(service.neko, entry)())["status"] == "ok"
    assert not host.config_writes


def test_route_entry_reads_catgirl_map_not_host_map():
    service, host, catgirl = setup_coop()
    with pytest.raises(STS2TransportError, match="actions probe"):
        asyncio.run(service.set_route(mode="mirror"))
    assert host.actions_reads == 0
    assert catgirl.reads == catgirl.actions_reads == 1

@pytest.mark.asyncio
async def test_solver_inflight_requests_are_not_shared_between_players():
    service, _, _ = setup_coop()
    runner = service._loop_runner
    gate = asyncio.Event()
    started = asyncio.Event()

    class PlanClient:
        def __init__(self, owner):
            self.owner = owner

        async def get_combat_plan(self):
            if self.owner == "host":
                started.set()
                await gate.wait()
            return {"owner": self.owner}

    first = asyncio.create_task(runner._fetch_combat_plan_single_flight(PlanClient("host")))
    await started.wait()
    second = asyncio.create_task(runner._fetch_combat_plan_single_flight(PlanClient("catgirl")))
    await asyncio.sleep(0)
    gate.set()
    host_plan, catgirl_plan = await asyncio.wait_for(asyncio.gather(first, second), timeout=2)
    assert host_plan == {"owner": "host"}
    assert catgirl_plan == {"owner": "catgirl"}
    assert runner._solver_fetch_coalesced == 0


def test_old_operation_is_rejected_even_after_current_snapshot_was_replaced():
    service, host, catgirl = setup_coop()
    old_operation = {"action_type": "end_turn", "_instance_client_id": id(host)}
    asyncio.run(service._ensure_gameplay_client())
    service._state.snapshot = {"_instance_client_id": id(catgirl)}
    with pytest.raises(STS2TransportError, match="操作所属实例已变化"):
        asyncio.run(service.execute_operation(old_operation))


def test_danmaku_entry_targets_catgirl_after_reload():
    service, host, catgirl = setup_coop()
    result = asyncio.run(service.neko.set_danmaku(True))
    assert result["mod_gate"]["applied"] is True
    assert not host.config_writes
    assert {"danmaku_push_enabled": True} in catgirl.config_writes


def test_explicit_host_return_allows_single_player_after_coop():
    service, host, _ = setup_coop()
    asyncio.run(service._ensure_gameplay_client())
    host.state["multiplayer"]["is_multiplayer"] = False
    asyncio.run(service.set_instance("host"))
    assert asyncio.run(service._ensure_gameplay_client()) is host


@pytest.mark.asyncio
async def test_continue_saved_run_does_not_capture_host_before_refresh():
    service, host, catgirl = setup_coop()
    executed = []

    async def refresh():
        await service._ensure_gameplay_client()
        service._state.snapshot = {"screen": "MAIN_MENU", "available_actions": [{"type": "continue_run"}]}

    async def execute(action):
        executed.append(action)

    service.refresh_state = refresh
    catgirl.execute_action = execute
    result = await service.neko.continue_saved_run()
    assert result["status"] == "ok"
    assert executed == ["continue_run"]
    assert not host.config_writes
