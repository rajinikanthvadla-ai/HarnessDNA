"""Executable entry point for the desktop release and MCP subprocess."""
import sys
from harnessdna.cli import main as cli
from harnessdna.desktop import main

if __name__ == "__main__":
    if len(sys.argv) > 1:
        raise SystemExit(cli())
    main()
