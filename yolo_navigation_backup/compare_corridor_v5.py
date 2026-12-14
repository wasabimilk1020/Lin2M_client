import argparse
import csv
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import torch
from ultralytics import YOLO

from .yolo_corridor_v5_live_test import suppress_duplicates

BASE = Path(__file__).resolve().parent


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument('--device', default='0')
  parser.add_argument('--conf', type=float, default=0.25)
  args = parser.parse_args()
  device = int(args.device) if args.device.isdigit() else args.device
  source = BASE / 'corridor_v5_comparison'
  with (source / 'expected.csv').open(encoding='utf-8', newline='') as f:
    cases = list(csv.DictReader(f))

  out = BASE / 'runs' / ('corridor_compare_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
  out.mkdir(parents=True)
  results = {}
  summaries = []

  for version in ('v3', 'v4', 'v5'):
    path = BASE / 'runs' / f'corridor_entrance_{version}' / 'weights' / 'best.pt'
    if not path.is_file():
      if version == 'v4':
        print('v4 모델 없음: 비교에서 제외')
        continue
      raise FileNotFoundError(path)
    model = YOLO(str(path))
    results[version] = {}
    hits = misses = extra = negative_fp = negative_frames = positive_frames = 0
    for case in cases:
      name = case['image']
      frame = cv2.imread(str(source / 'images' / name))
      if frame is None:
        raise RuntimeError(f'이미지 읽기 실패: {name}')
      result = model.predict(source=frame, imgsz=512, conf=args.conf, device=device, verbose=False)[0]
      raw = result.boxes.data.cpu().tolist()
      detections = suppress_duplicates(raw)
      present = bool(int(case['stair_present']))
      truth = tuple(int(case[k]) for k in ('x1', 'y1', 'x2', 'y2')) if present else None
      matched = 0
      if present:
        positive_frames += 1
        a, b, c, d = truth
        cv2.rectangle(frame, (a, b), (c, d), (255, 180, 0), 2)
      else:
        negative_frames += 1
        negative_fp += bool(detections)
      for x1, y1, x2, y2, confidence, class_id in detections:
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        correct = present and a <= cx <= c and b <= cy <= d
        matched += int(correct)
        color = (80, 229, 138) if correct else (20, 70, 255)
        x1, y1, x2, y2 = map(round, (x1, y1, x2, y2))
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        cv2.putText(frame, f'{confidence:.0%}', (x1, max(22, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX, .7, color, 2)
      if present:
        hits += bool(matched)
        misses += not bool(matched)
      extra += len(detections) - int(bool(matched))
      title = f'{version} | found {len(detections)} (raw {len(raw)}) | expected {int(present)}'
      cv2.rectangle(frame, (0, 0), (frame.shape[1], 30), (20, 20, 20), -1)
      cv2.putText(frame, title, (10, 22), cv2.FONT_HERSHEY_SIMPLEX, .65, (255, 255, 255), 1, cv2.LINE_AA)
      results[version][name] = frame
    summary = [version, positive_frames, hits, misses, negative_frames, negative_fp, extra]
    summaries.append(summary)
    print(f'{version}: 정상 검출 {hits}/{positive_frames}, 미탐 {misses}, 배경 오탐 {negative_fp}/{negative_frames}, 추가 탐지 {extra}')
    del result, model
    if torch.cuda.is_available():
      torch.cuda.empty_cache()

  for case in cases:
    name = case['image']
    panels = [cv2.resize(frames[name], (960, 540)) for frames in results.values()]
    if not cv2.imwrite(str(out / name), np.vstack(panels)):
      raise RuntimeError(f'비교 이미지 저장 실패: {name}')
  with (out / 'summary.csv').open('w', encoding='utf-8-sig', newline='') as f:
    writer = csv.writer(f)
    writer.writerow(['model', 'positive_frames', 'hits', 'misses', 'negative_frames', 'negative_false_positive_frames', 'extra_detections'])
    writer.writerows(summaries)
  print('비교 결과:', out)
  print('중심점 기반 간이 비교이며 표준 mAP 평가가 아닙니다.')


if __name__ == '__main__':
  main()
