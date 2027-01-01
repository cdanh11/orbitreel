"""Module entrypoint for `python -m hunter`."""

from __future__ import annotations

import sys

from hunter.cli import main

if __name__ == "__main__":
    sys.exit(main())
