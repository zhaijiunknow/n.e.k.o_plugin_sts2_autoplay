"""Companion module installed INSIDE NEKO Live; never scrapes private files or LLM chat snippets."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from collections import deque

COMMAND = re.compile(r"^投票 [A-F0-9]{8} [1-9][0-9]?$")


class VoteEventBridge:
    def __init__(self, runtime, *, clock=time.time):
        self.runtime = runtime
        self.clock = clock
        self.events = deque(maxlen=4096)
        self.identity = None
        self.session = ""
        self.salt = b""
        self.cursor = 0
        self.unsubscribe = runtime.event_bus.subscribe("danmaku", self.receive, owner="sts2_vote_bridge")

    def close(self):
        self.unsubscribe()
        self.events.clear()

    def sync(self):
        runtime = self.runtime
        provider = getattr(runtime, "live_provider", None)
        connected = bool(getattr(getattr(runtime, "safety_guard", None), "connected", False))
        identity = (getattr(runtime, "_live_session_generation", 0),
                    getattr(provider, "platform", ""), provider.configured_room_ref() if provider else "",
                    bool(getattr(runtime, "_accepting_live_events", False)) and connected)
        if identity != self.identity:
            self.identity = identity
            self.session, self.salt = secrets.token_hex(16), secrets.token_bytes(32)
            self.events.clear()
            self.cursor = 0
        return bool(identity[0] and identity[1] and identity[2] and identity[3])

    def receive(self, event):
        if not self.sync() or getattr(event, "source", "") != "live":
            return
        if (getattr(event, "type", "") != "danmaku"
                or getattr(event, "session_generation", 0) != self.identity[0]):
            return
        payload = getattr(event, "payload", None)
        if not isinstance(payload, dict):
            return
        text = payload.get("text") or payload.get("danmaku_text")
        uid = str(getattr(event, "uid", "") or "")
        if not uid or len(uid) > 128 or not isinstance(text, str) or not COMMAND.fullmatch(text):
            return
        voter = hmac.new(self.salt, uid.encode(), hashlib.sha256).hexdigest()
        self.cursor += 1
        self.events.append({"seq": self.cursor, "voter": voter, "text": text, "received_at": self.clock()})

    def read(self, since=-1):
        available = self.sync()
        if type(since) is not int or since < -1:
            raise ValueError("since must be an integer >= -1")
        # First call takes a high-water mark, not chat history from before this round.
        gap = since != -1 and (since > self.cursor or bool(self.events and since < self.events[0]["seq"] - 1))
        return {"protocol": 1, "available": available, "session": self.session, "cursor": self.cursor,
                "gap": gap, "events": [dict(e) for e in self.events if e["seq"] > since] if since >= 0 and not gap else []}


def read_vote_events(runtime, since=-1):
    bridge = getattr(runtime, "_sts2_vote_bridge", None)
    if bridge is None:
        bridge = runtime._sts2_vote_bridge = VoteEventBridge(runtime)
    return bridge.read(since)


def close_vote_bridge(runtime):
    bridge = getattr(runtime, "_sts2_vote_bridge", None)
    if bridge is not None:
        bridge.close()
        runtime._sts2_vote_bridge = None
