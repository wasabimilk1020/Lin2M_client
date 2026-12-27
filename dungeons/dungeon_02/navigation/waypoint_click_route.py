"""Connect the shared waypoint entry points to dungeon_02's YOLO route."""
from . import r01_j01


def initialize_navigation(device=0, dungeon_id='dungeon_02'):
  if dungeon_id != 'dungeon_02':
    raise ValueError(f'지원하지 않는 던전: {dungeon_id}')
  from yolo_navigation.model_cache import load_model
  load_model(r01_j01.WEIGHTS, device)
  load_model(r01_j01.EXT_WEIGHTS, device)


def live(show_overlay=True, use_candidates=True, goal=None, dungeon_id='dungeon_02', hwnd=None):
  if dungeon_id != 'dungeon_02':
    raise ValueError(f'지원하지 않는 던전: {dungeon_id}')
  return r01_j01.run(auto_start=True, show_overlay=show_overlay,
                     target='R04' if goal is None else goal, hwnd=hwnd)
