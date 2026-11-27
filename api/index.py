"""Vercel Serverless Function entrypoint exposing the FastAPI application."""

import sys
from pathlib import Path

_BACKEND_DIR = str(Path(__file__).resolve().parents[1] / "backend")
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from app.main import app  # noqa: E402, F401
