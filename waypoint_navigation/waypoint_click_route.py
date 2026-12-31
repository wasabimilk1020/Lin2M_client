# -*- coding: utf-8 -*-
"""Select the requested dungeon's navigation, preserving the public entry points."""
import argparse
from importlib import import_module
from log_context import trace_step, log_event

from . import dungeon_paths as data_paths


def navigation_module(dungeon_id):
  data_paths.validate_dungeon_id(dungeon_id)
  name = f'dungeons.{dungeon_id}.navigation.waypoint_click_route'
  try:
    return import_module(name)
  except ModuleNotFoundError as exc:
    if exc.name and (name == exc.name or name.startswith(exc.name + '.')):
      raise FileNotFoundError(f'던전 이동 코드 없음: {dungeon_id}') from exc
    raise


def initialize_navigation(device=0, dungeon_id=data_paths.DEFAULT_DUNGEON):
  return navigation_module(dungeon_id).initialize_navigation(device=device, dungeon_id=dungeon_id)


@trace_step
def live(show_overlay=True, use_candidates=True, goal=None, dungeon_id=data_paths.DEFAULT_DUNGEON, hwnd=None):
  log_event('navigation', 'TARGET', dungeon_id=dungeon_id, goal=goal, hwnd=hwnd)
  options = {} if hwnd is None else {'hwnd': hwnd}
  return navigation_module(dungeon_id).live(show_overlay=show_overlay, use_candidates=use_candidates,
                                           goal=goal, dungeon_id=dungeon_id, **options)


def main():
  parser = argparse.ArgumentParser(description='녹화된 웨이포인트 자동 이동')
  parser.add_argument('--no-overlay',action='store_true')
  parser.add_argument('--existing-refs-only',action='store_true',help='영상 신규 후보 레퍼런스 사용 안 함')
  parser.add_argument('--goal',help='도착 웨이포인트 (예: R10)')
  parser.add_argument('--dungeon',default=data_paths.DEFAULT_DUNGEON,help='던전 데이터 폴더 ID')
  args = parser.parse_args()
  return live(not args.no_overlay,not args.existing_refs_only,args.goal,dungeon_id=args.dungeon)


if __name__=='__main__':
  raise SystemExit(0 if main() else 1)
