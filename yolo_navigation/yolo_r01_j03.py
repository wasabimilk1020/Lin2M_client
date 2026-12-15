# -*- coding: utf-8 -*-
"""R01 -> J01 -> J02 -> J03: run the existing stages in sequence."""
import argparse

from . import yolo_r01_j01, yolo_j01_j02, yolo_j02_j03


def run(device=0):
  stages = (
    ('R01 -> J01', yolo_r01_j01.run, {}),
    ('J01 -> J02', yolo_j01_j02.run, {'auto_start': True}),
    ('J02 -> J03', yolo_j02_j03.run, {'auto_start': True}),
  )
  for route, stage, options in stages:
    print(f'[ROUTE] START {route}', flush=True)
    if stage(device=device, **options) is not True:
      print(f'[ROUTE] STOP {route}', flush=True)
      return False
    print(f'[ROUTE] COMPLETE {route}', flush=True)
  print('[ROUTE] COMPLETE R01 -> J03', flush=True)
  return True


def main():
  parser = argparse.ArgumentParser(description='R01 -> J01 -> J02 -> J03 통합 이동')
  parser.add_argument('--device', default='0')
  args = parser.parse_args()
  return run(int(args.device) if args.device.isdigit() else args.device)


if __name__ == '__main__':
  raise SystemExit(0 if main() else 1)
