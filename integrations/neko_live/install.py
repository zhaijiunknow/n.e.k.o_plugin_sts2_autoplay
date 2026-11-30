"""Explicit companion source update; no auto-discovery or automatic live deployment."""
from __future__ import annotations

import argparse
import ast
from pathlib import Path

ENTRY = """
    @plugin_entry(
        id="get_sts2_vote_events", name="尖塔投票事件流",
        description="只读、匿名化的当前直播场次投票命令游标；不接受游戏动作或观众伪造事件。",
        input_schema={"type": "object", "properties": {"since": {"type": "integer", "minimum": -1}},
                      "additionalProperties": False},
        metadata={"agent_auto": False},
    )
    async def get_sts2_vote_events(self, since=-1, **_):
        from .sts2_vote_bridge import read_vote_events
        return Ok(read_vote_events(self._runtime(), since))
"""


def patch_source(source: str) -> str:
    tree = ast.parse(source)
    cls = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "NekoLivePlugin"), None)
    if cls is None or "self.runtime" not in source or "plugin_entry" not in source:
        raise ValueError("Unsupported NEKO Live layout; no files changed")
    if not any(isinstance(n, ast.AsyncFunctionDef) and n.name == "get_sts2_vote_events" for n in cls.body):
        lines = source.splitlines(keepends=True)
        lines.insert(cls.end_lineno, "\n" + ENTRY + "\n")
        source = "".join(lines)
    stop = "        if self.runtime:\n            await self.runtime.stop()"
    replacement = ("        if self.runtime:\n            from .sts2_vote_bridge import close_vote_bridge\n"
                   "            close_vote_bridge(self.runtime)\n            await self.runtime.stop()")
    if "close_vote_bridge(self.runtime)" not in source:
        if stop not in source:
            raise ValueError("Unsupported NEKO Live stop lifecycle; no files changed")
        source = source.replace(stop, replacement, 1)
    ast.parse(source)
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--neko-live-root", required=True, type=Path)
    parser.add_argument("--apply", action="store_true", help="Write source files (stop NEKO Live first)")
    args = parser.parse_args()
    target = args.neko_live_root.resolve(strict=True)
    entry = target / "__init__.py"
    source = entry.read_text(encoding="utf-8")
    patched = patch_source(source)
    bridge = Path(__file__).resolve().with_name("sts2_vote_bridge.py")
    print(f"NEKO Live companion bridge target: {target}")
    if not args.apply:
        print("Dry run OK. Stop NEKO Live, then rerun with --apply and restart it.")
        return
    backup = target / "__init__.py.before-sts2-votes"
    if not backup.exists():
        backup.write_text(source, encoding="utf-8")
    (target / "sts2_vote_bridge.py").write_bytes(bridge.read_bytes())
    entry.write_text(patched, encoding="utf-8")
    print("Updated companion source. Restart/repackage NEKO Live; its updates may overwrite this bridge.")


if __name__ == "__main__":
    main()
