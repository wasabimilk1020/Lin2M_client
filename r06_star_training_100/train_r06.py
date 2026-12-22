"""Train the R06-only checkpoint. Existing deployed weights are never overwritten."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'dataset'
NAMES = ['j02_brazier', 'r06_star_hub']
DEFAULT_BASE = ROOT.parent / 'yolo_navigation' / 'route_landmarks.pt'


def check_dataset():
  for split in ('train', 'val'):
    images = sorted((DATA / 'images' / split).glob('*.jpg'))
    labels = sorted((DATA / 'labels' / split).glob('*.txt'))
    if not images or {p.stem for p in images} != {p.stem for p in labels}:
      raise ValueError(f'{split}: missing images or labels')
    positive = 0
    for p in labels:
      rows = p.read_text(encoding='utf-8').strip().splitlines()
      if not rows:
        continue
      if len(rows) != 1:
        raise ValueError(f'Multiple labels: {p}')
      cls, x, y, w, h = map(float, rows[0].split())
      if cls != 1 or not (0 < w <= 1 and 0 < h <= 1 and w/2 <= x <= 1-w/2 and h/2 <= y <= 1-h/2):
        raise ValueError(f'Invalid label: {p}')
      positive += 1
    print(f'{split}: {len(images)} images ({positive} positive, {len(images)-positive} negative)')


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument('--base', type=Path, default=DEFAULT_BASE)
  parser.add_argument('--device', default='0')
  parser.add_argument('--epochs', type=int, default=100)
  parser.add_argument('--batch', type=int, default=4)
  parser.add_argument('--check-only', action='store_true')
  args = parser.parse_args()
  check_dataset()
  if args.check_only:
    return

  base = args.base.resolve()
  if not base.is_file():
    raise FileNotFoundError(f'Base model not found: {base}')
  # Absolute paths avoid Ultralytics dataset-root differences on Windows.
  cfg = DATA / 'data.local.yaml'
  cfg.write_text(json.dumps({
    'path': DATA.as_posix(),
    'train': 'images/train',
    'val': 'images/val',
    'names': NAMES
  }, ensure_ascii=False, indent=2), encoding='utf-8')

  from ultralytics import YOLO
  net = YOLO(str(base))
  if [net.names[i] for i in range(len(net.names))] != NAMES:
    raise ValueError(f'Unexpected model classes: {net.names}')
  net.train(
    data=str(cfg), device=args.device, epochs=args.epochs,
    imgsz=640, batch=args.batch, workers=0, amp=False,
    project=str(ROOT / 'runs'), name='fit', exist_ok=False,
    mosaic=0., translate=.16, scale=.16, hsv_v=.35,
    fliplr=0., freeze=10, patience=0, plots=True,
    cache=True, save_period=5, optimizer='AdamW', lr0=.002,
    seed=0, verbose=False
  )
  print('Best checkpoint:', net.trainer.best)
  print('Final checkpoint:', net.trainer.last)
  print('Existing yolo_navigation/r06_star_wide.pt has not been changed.')


if __name__ == '__main__':
  main()
