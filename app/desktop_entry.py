"""Frozen-safe desktop entry point launching the FastAPI/Uvicorn server for Electron."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import uvicorn

# Ensure project root is importable when invoked directly from source
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.web_server import create_app  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Soulstealer Desktop Backend")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.getenv("SOULSTEALER_PORT", "8765")))
    args = parser.parse_args()

    app = create_app()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
