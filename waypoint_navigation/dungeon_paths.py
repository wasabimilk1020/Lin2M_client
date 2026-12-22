"""Data paths for the current dungeon. Keep runtime logs in their existing folders."""
from pathlib import Path

DUNGEON_DIR = Path(__file__).resolve().parents[1] / 'dungeons' / 'dungeon_01'
MAPS = DUNGEON_DIR / 'maps'
RECORDINGS = DUNGEON_DIR / 'recordings'
REFS = DUNGEON_DIR / 'refs'
MODELS = DUNGEON_DIR / 'models'
