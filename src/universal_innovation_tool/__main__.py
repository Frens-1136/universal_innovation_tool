"""Module entry point for `python -m universal_innovation_tool`."""

from __future__ import annotations

import sys

from universal_innovation_tool.server import main

if __name__ == "__main__":
    sys.exit(main())
