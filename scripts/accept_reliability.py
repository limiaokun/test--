"""Backward-compatible shim — prefer scripts/accept.py --reliability."""

from __future__ import annotations

from accept import main

if __name__ == "__main__":
    raise SystemExit(main(["--reliability"]))
