"""Gameplay routing; co-op room lifecycle deliberately stays on the host."""
from __future__ import annotations

from typing import Any

from .transport_client import STS2TransportClient, STS2TransportError


class ServiceGameplayMixin:
    @staticmethod
    def _host_has_coop_session(payload: Any) -> bool:
        if not isinstance(payload, dict):
            return False
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        multiplayer = data.get("multiplayer")
        if not isinstance(multiplayer, dict):
            return False
        # A directly configured joining client already is the controlled player.
        return (multiplayer.get("is_multiplayer") is True
                and str(multiplayer.get("net_game_type", "")).lower() != "client")

    async def _ensure_gameplay_client(self, *, raw_state: dict[str, Any] | None = None) -> STS2TransportClient:
        """Discover co-op after reload/UI hosting, and never fall back to controlling its host.

        A live multiplayer session (not persisted coop_enabled, nor an idle child process)
        triggers routing. Once discovered, retain the target through disconnects/end screens.
        Passing raw_state lets the polling loop reuse its read and retain /state fallback.
        """
        client = self._require_client()
        if self._state.active_instance == self.INSTANCE_CATGIRL:
            return client
        required = getattr(self, "_coop_gameplay_required", False)
        if not required:
            if raw_state is None:
                read = getattr(client, "get_state", None)
                if read is not None:
                    try:
                        raw_state = await read()
                    except Exception:
                        # Existing single-player /actions fallback must still work.
                        raw_state = self._state.raw_state
            required = self._host_has_coop_session(raw_state)
        if not required:
            return client
        self._coop_gameplay_required = True
        result = await self.switch_active_instance(self.INSTANCE_CATGIRL, reason="coop_gameplay_entry")
        if not result.get("switched"):
            raise STS2TransportError("联机游玩需要猫娘实例，但无法读取猫娘端口；未向主机发送控制指令。")
        return self._require_client()

    def _clear_instance_gameplay_state(self) -> None:
        """Old player card indices/plans must never cross the instance boundary."""
        self._state.snapshot = {}
        self._state.raw_state = {}
        self._state.raw_actions = {}
        self._state.latest_snapshot_summary = {}
        self._state.force_replan_requested = True
        self._invalidate_combat_plan_cache(reason="instance_changed")
