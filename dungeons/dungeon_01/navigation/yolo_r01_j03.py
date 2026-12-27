# -*- coding: utf-8 -*-
"""R01 -> J01 -> J02 -> J03: run the existing stages in sequence."""
import argparse
from debug_cleanup import new_debug_run
from pathlib import Path
from ..paths import RUNS

from . import yolo_r01_j01, yolo_j01_j02, yolo_j02_j03

FLOOR_PATH = RUNS / 'floor_pattern_v7' / 'weights' / 'best.pt'
J02_FLOOR_PATH = FLOOR_PATH.parent.parent.parent / 'floor_pattern_v9' / 'weights' / 'best.pt'


def preload_models(device=0):
  from yolo_navigation.model_cache import load_model
  from .yolo_pillar_live_test import MODEL_PATH as PILLAR_PATH
  from .yolo_corridor_v5_live_test import MODEL_PATH as STAIR_PATH
  from .obstacle_avoidance import MODEL_PATH as OBSTACLE_PATH

  for path in (FLOOR_PATH, PILLAR_PATH, STAIR_PATH):
    load_model(path, device)
  if J02_FLOOR_PATH.is_file():
    load_model(J02_FLOOR_PATH, device)
  obstacle_model = load_model(OBSTACLE_PATH, device)
  if obstacle_model.task != "segment":
    raise ValueError("장애물 모델은 segmentation 모델이어야 합니다.")


def run(device=0, stop_at='J03', auto_start=False, show_overlay=True, keep_serial=False, r05_exit=False, debug_run=None,
        capture_session=None):
  from yolo_navigation.model_cache import load_model
  from serial_comm import close_serial
  from waypoint_navigation.game_capture import YoloCapture
  from waypoint_navigation.settings import GAME_REGION

  stage_count = {'J01': 1, 'J02': 2, 'J03': 3}.get(stop_at)
  if stage_count is None:
    raise ValueError(f'지원하지 않는 YOLO 종료 지점: {stop_at}')

  floor_path = FLOOR_PATH
  if not floor_path.is_file():
    raise FileNotFoundError(f'통합 이동에 필요한 v7 문양 모델 없음: {floor_path}')
  floor_model = load_model(floor_path, device)
  shared_floor = (floor_path, floor_model)
  print(f'[ROUTE] FLOOR MODEL {floor_path}', flush=True)

  debug_run = debug_run or new_debug_run()
  stages = (
    ('R01 -> J01', yolo_r01_j01.run, {'auto_start': auto_start}),
    ('J01 -> J02', yolo_j01_j02.run, {'auto_start': True, 'r05_exit': r05_exit and stop_at == 'J02'}),
    ('J02 -> J03', yolo_j02_j03.run, {'auto_start': True}),
  )
  own_capture = capture_session is None
  if own_capture:
    capture_session = YoloCapture(GAME_REGION)
  try:
    for route, stage, options in stages[:stage_count]:
      print(f'[ROUTE] START {route}', flush=True)
      stage_floor = shared_floor
      if stage is yolo_j01_j02.run and J02_FLOOR_PATH.is_file():
        stage_floor = (J02_FLOOR_PATH, load_model(J02_FLOOR_PATH, device))
        print(f'[ROUTE] FLOOR MODEL {J02_FLOOR_PATH}', flush=True)
      if stage(device=device, shared_floor=stage_floor, keep_serial=True,
               show_overlay=show_overlay, debug_run=debug_run, capture_session=capture_session, **options) is not True:
        print(f'[ROUTE] STOP {route}', flush=True)
        return False
      print(f'[ROUTE] COMPLETE {route}', flush=True)
    print(f'[ROUTE] COMPLETE R01 -> {stop_at}', flush=True)
    return True
  finally:
    try:
      if not keep_serial:
        close_serial()
    finally:
      if own_capture:
        capture_session.close()

def main():
  parser = argparse.ArgumentParser(description='R01 -> J01 -> J02 -> J03 통합 이동')
  parser.add_argument('--device', default='0')
  args = parser.parse_args()
  return run(int(args.device) if args.device.isdigit() else args.device)


if __name__ == '__main__':
  raise SystemExit(0 if main() else 1)
