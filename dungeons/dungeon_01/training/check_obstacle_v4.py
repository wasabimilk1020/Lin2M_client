"""Compare v3 and v4 using new negative validation images and the failed frame."""
import argparse
from pathlib import Path
from ..paths import RUNS

import cv2
from ultralytics import YOLO
from ..navigation.obstacle_avoidance import detect_obstacles, avoid


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument('--device', default='0')
  args = parser.parse_args()
  device = int(args.device) if args.device.isdigit() else args.device
  base = Path(__file__).resolve().parent
  data = base / 'dataset' / 'obstacle_v4_additions' / 'images'
  negatives = sorted((data / 'val').glob('*.jpg'))
  failure = data / 'train' / 'char_v4_failure_20261215_0019.jpg'
  if len(negatives) != 4 or not failure.is_file():
    raise FileNotFoundError('v4 추가 검증 이미지 누락')
  for version in ('v3', 'v4'):
    model = YOLO(str(RUNS / f'obstacle_{version}' / 'weights' / 'best.pt'))
    false_positives = 0
    for p in negatives:
      frame = cv2.imread(str(p))
      _, boxes = detect_obstacles(model, frame, device)
      false_positives += len(boxes)
      print(version, p.name, 'false detections:', len(boxes))
    print(version, 'negative validation false detections:', false_positives)
    frame = cv2.imread(str(failure))
    mask, boxes = detect_obstacles(model, frame, device)
    key = avoid('d', None, mask, (640, 415), (.46, -1.), (1., .48), excluded=('wd',))
    print(version, '0019 training regression:',
          'foot_blocked=', bool(mask[415,640]), 'key=', key or 'STOP',
          'detections=', len(boxes))


if __name__ == '__main__':
  main()
