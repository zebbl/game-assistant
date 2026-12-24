"""Kern-Tests laufen ohne Home Assistant: `kern` wird direkt importiert."""

import sys
from pathlib import Path

PFAD = Path(__file__).resolve().parents[2] / "custom_components" / "game_assistant"
sys.path.insert(0, str(PFAD))
sys.path.insert(0, str(Path(__file__).resolve().parent))
