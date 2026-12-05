"""Module entrypoint allowing `python3 -m tools <command>`."""

from __future__ import annotations

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
