"""Convenience wrapper for the distributable companion installer."""
from pathlib import Path
from runpy import run_path

if __name__ == "__main__":
    run_path(str(Path(__file__).resolve().parents[1] / "integrations/neko_live/install.py"), run_name="__main__")
