"""The entry point on Vercel: the same FastAPI app as everywhere else. vercel.json sends /api there."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "backend"))

from app.main import app  # noqa: F401
