# -*- coding: utf-8 -*-
"""R01 -> J01 -> J02 -> J03: run the existing stages in sequence."""
import argparse
from pathlib import Path

from . import yolo_r01_j01, yolo_j01_j02, yolo_j02_j03


def run(device=0):
  import numpy as np
  from ultralytics import YOLO
  from serial_comm import close_serial

  floor_path = Path(__file__).resolve().parent / 'runs' / 'floor_pattern_v7' / 'weights' / 'best.pt'
  if not floor_path.is_file():
    raise FileNotFoundError(f'통합 이동에 필요한 v7 문양 모델 없음: {floor_path}')
  floor_model = YOLO(str(floor_path))
  floor_model.predict(source=np.zeros((720, 1280, 3), np.uint8), imgsz=512,
                      conf=.25, device=device, verbose=False)
  shared_floor = (floor_path, floor_model)
  print(f'[ROUTE] FLOOR MODEL {floor_path}', flush=True)

  stages = (
    ('R01 -> J01', yolo_r01_j01.run, {}),
    ('J01 -> J02', yolo_j01_j02.run, {'auto_start': True}),
    ('J02 -> J03', yolo_j02_j03.run, {'auto_start': True}),
  )
  try:
    for route, stage, options in stages:
      print(f'[ROUTE] START {route}', flush=True)
      if stage(device=device, shared_floor=shared_floor, keep_serial=True, **options) is not True:
        print(f'[ROUTE] STOP {route}', flush=True)
        return False
      print(f'[ROUTE] COMPLETE {route}', flush=True)
    print('[ROUTE] COMPLETE R01 -> J03', flush=True)
    return True
  finally:
    close_serial()

def main():
  parser = argparse.ArgumentParser(description='R01 -> J01 -> J02 -> J03 통합 이동')
  parser.add_argument('--device', default='0')
  args = parser.parse_args()
  return run(int(args.device) if args.device.isdigit() else args.device)


if __name__ == '__main__':
  raise SystemExit(0 if main() else 1)
