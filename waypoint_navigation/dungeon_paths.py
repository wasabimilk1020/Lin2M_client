"""Data paths for the current dungeon. Keep runtime logs in their existing folders."""
from pathlib import Path
import re

DUNGEONS_DIR = Path(__file__).resolve().parents[1] / 'dungeons'
DEFAULT_DUNGEON = 'dungeon_01'
DUNGEON_DIR = DUNGEONS_DIR / DEFAULT_DUNGEON
MAPS = DUNGEON_DIR / 'maps'
RECORDINGS = DUNGEON_DIR / 'recordings'
REFS = DUNGEON_DIR / 'refs'
MODELS = DUNGEON_DIR / 'models'


def validate_dungeon_id(dungeon_id):
  if not isinstance(dungeon_id, str) or not re.fullmatch(r'[a-zA-Z0-9_-]+', dungeon_id):
    raise ValueError(f'잘못된 던전 ID: {dungeon_id}')


def select_dungeon(dungeon_id):
  global DUNGEON_DIR, MAPS, RECORDINGS, REFS, MODELS

  validate_dungeon_id(dungeon_id)
  directory = DUNGEONS_DIR / dungeon_id
  required = ('maps', 'recordings', 'refs', 'models') if dungeon_id == DEFAULT_DUNGEON else ('maps', 'models')
  for name in required:
    if not (directory / name).is_dir():
      raise FileNotFoundError(f'던전 데이터 폴더 없음: {directory / name}')
  if directory == DUNGEON_DIR:
    return False
  DUNGEON_DIR = directory
  MAPS = directory / 'maps'
  RECORDINGS = directory / 'recordings'
  REFS = directory / 'refs'
  MODELS = directory / 'models'
  return True
