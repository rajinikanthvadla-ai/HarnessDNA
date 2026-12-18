"""Stable source/installed entry point for MCP processes launched in another cwd."""
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from harnessdna.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
