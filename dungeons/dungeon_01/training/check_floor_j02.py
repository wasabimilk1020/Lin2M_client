"""Compare v6/v7 checkpoints on the separately recorded J02 failure frames."""
import argparse
from pathlib import Path
from ..paths import RUNS

BASE = Path(__file__).resolve().parent
DATA = BASE / 'dataset' / 'floor_pattern'


def iou(a, b):
  x1, y1 = max(a[0], b[0]), max(a[1], b[1])
  x2, y2 = min(a[2], b[2]), min(a[3], b[3])
  intersection = max(0., x2 - x1) * max(0., y2 - y1)
  union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - intersection
  return intersection / union if union > 0 else 0.


def ground_truth(path, width, height):
  boxes = []
  for line in path.read_text(encoding='utf-8').splitlines():
    if not line.strip():
      continue
    cls, cx, cy, w, h = map(float, line.split())
    if cls != 0:
      raise ValueError(f'예상하지 못한 클래스: {path}')
    boxes.append(((cx-w/2)*width, (cy-h/2)*height, (cx+w/2)*width, (cy+h/2)*height))
  return boxes


def counts(predictions, labels, threshold):
  unmatched = set(range(len(labels)))
  tp = fp = 0
  for box in sorted(predictions, key=lambda b: b[4], reverse=True):
    if box[4] < threshold:
      continue
    match = max(unmatched, key=lambda i: iou(box, labels[i]), default=None)
    if int(box[5]) == 0 and match is not None and iou(box, labels[match]) >= .5:
      unmatched.remove(match)
      tp += 1
    else:
      fp += 1
  return tp, fp, len(unmatched)


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument('--device', default='0')
  parser.add_argument('--weights', nargs='+', default=None)
  args = parser.parse_args()
  from ultralytics import YOLO
  import cv2

  files = sorted((DATA / 'images' / 'val').glob('j02_v7_debug_*.jpg'))
  if len(files) < 4:
    raise RuntimeError('J02 검증 이미지 4장이 필요합니다.')
  paths = [Path(p) for p in args.weights] if args.weights else [
    RUNS / f'floor_pattern_v{v}' / 'weights' / f'{name}.pt'
    for v in (6, 7) for name in ('best', 'last')]
  device = int(args.device) if args.device.isdigit() else args.device
  thresholds = (.05, .10, .25)
  evaluated = 0
  for path in paths:
    if not path.is_file():
      print(f'SKIP: {path}')
      continue
    evaluated += 1
    print(f'\nMODEL: {path}')
    model = YOLO(str(path))
    totals = {t: [0, 0, 0] for t in thresholds}
    for image_path in files:
      frame = cv2.imread(str(image_path))
      if frame is None:
        raise RuntimeError(f'이미지 로드 실패: {image_path}')
      h, w = frame.shape[:2]
      labels = ground_truth(DATA / 'labels' / 'val' / (image_path.stem + '.txt'), w, h)
      result = model.predict(source=frame, imgsz=512, conf=.05, device=device, verbose=False)[0]
      predictions = result.boxes.data.cpu().tolist()
      match = max((b[4] for b in predictions if int(b[5]) == 0 and any(iou(b, a) >= .5 for a in labels)), default=0.)
      other = max((b[4] for b in predictions if int(b[5]) != 0 or not any(iou(b, a) >= .5 for a in labels)), default=0.)
      print(f'{image_path.name}: GT={len(labels)} match_conf={match:.3f} other_conf={other:.3f}')
      for t in thresholds:
        for i, n in enumerate(counts(predictions, labels, t)):
          totals[t][i] += n
    for t, (tp, fp, fn) in totals.items():
      print(f'conf={t:.2f} TP={tp} FP={fp} FN={fn} (IoU >= 0.50)')
  if not evaluated:
    raise FileNotFoundError('비교할 v6/v7 가중치가 없습니다.')


if __name__ == '__main__':
  main()
