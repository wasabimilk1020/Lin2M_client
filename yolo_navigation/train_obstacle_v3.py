import argparse
from pathlib import Path

import yaml
from ultralytics import YOLO


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument('--device', default='0')
  parser.add_argument('--epochs', type=int, default=80)
  parser.add_argument('--batch', type=int, default=4)
  args = parser.parse_args()
  base = Path(__file__).resolve().parent
  data = base / 'dataset' / 'obstacle_v3'
  run = base / 'runs' / 'obstacle_v3'
  if run.exists():
    raise FileExistsError(f'기존 결과 폴더를 백업하세요: {run}')
  for split in ('train', 'val'):
    images = sorted((data / 'images' / split).glob('*.jpg'))
    labels = [data / 'labels' / split / (p.stem + '.txt') for p in images]
    if not images or any(not p.is_file() for p in labels):
      raise RuntimeError(f'{split} 이미지/라벨 누락')
    counts = {0: 0, 1: 0}
    for label in labels:
      for line in label.read_text(encoding='utf-8').splitlines():
        parts = line.split()
        if len(parts) < 7 or len(parts) % 2 != 1 or parts[0] not in ('0', '1'):
          raise ValueError(f'잘못된 segmentation 라벨: {label}')
        if any(not 0 <= float(v) <= 1 for v in parts[1:]):
          raise ValueError(f'라벨 범위 오류: {label}')
        counts[int(parts[0])] += 1
    if not all(counts.values()):
      raise RuntimeError(f'{split} 클래스 누락: {counts}')
    print(f'{split}: {len(images)} images, {counts}')
  config = yaml.safe_load((data / 'data.yaml').read_text(encoding='utf-8'))
  if config['names'] != {0: 'obstacle', 1: 'left_rock'}:
    raise ValueError('클래스 설정 오류')
  config['path'] = data.as_posix()
  local = data / 'data_local.yaml'
  local.write_text(yaml.safe_dump(config, sort_keys=False), encoding='utf-8')
  weights = base / 'runs' / 'obstacle_v2' / 'weights' / 'best.pt'
  if not weights.is_file():
    raise FileNotFoundError(f'기존 obstacle_v2 가중치 없음: {weights}')
  model = YOLO(str(weights))
  if model.task != 'segment':
    raise ValueError('기존 obstacle_v2 가중치는 segmentation 모델이어야 합니다.')
  model.train(data=str(local), epochs=args.epochs, imgsz=512, batch=args.batch,
              device=int(args.device) if args.device.isdigit() else args.device,
              workers=0, amp=False, mosaic=0., fliplr=0., flipud=0.,
              degrees=0., perspective=0., project=str(base / 'runs'), name='obstacle_v3',
              exist_ok=False, seed=0)
  print('새 모델:', model.trainer.save_dir / 'weights' / 'best.pt')


if __name__ == '__main__':
  main()
