import argparse
import hashlib
import shutil
from pathlib import Path

import yaml


CLASSES = {0: 'obstacle', 1: 'left_rock'}


def prepare_dataset(base):
  source = base / 'dataset' / 'obstacle_v3'
  additions = base / 'dataset' / 'obstacle_v4_additions'
  data = base / 'dataset' / 'obstacle_v4'
  config = yaml.safe_load((source / 'data.yaml').read_text(encoding='utf-8'))
  if config['names'] != CLASSES:
    raise ValueError('기존 v3 클래스 설정 불일치')
  config = {'path': data.as_posix(), 'train': 'images/train',
            'val': 'images/val', 'names': CLASSES}
  pending = []
  hashes = {}
  for split in ('train', 'val'):
    counts = {0: 0, 1: 0}
    n = negatives = 0
    stems = set()
    for origin in (source, additions):
      images = sorted((origin / 'images' / split).glob('*.jpg'))
      labels = origin / 'labels' / split
      if not images or {p.stem for p in images} != {p.stem for p in labels.glob('*.txt')}:
        raise RuntimeError(f'이미지/라벨 누락: {origin} {split}')
      for img in images:
        if img.stem in stems:
          raise ValueError(f'중복 파일명: {img}')
        stems.add(img.stem)
        digest = hashlib.sha256(img.read_bytes()).hexdigest()
        if digest in hashes and hashes[digest] != split:
          raise ValueError(f'train/val 이미지 중복: {img}')
        hashes[digest] = split
        label = labels / (img.stem + '.txt')
        lines = label.read_text(encoding='utf-8').splitlines()
        if not lines:
          negatives += 1
        for line in lines:
          parts = line.split()
          if len(parts) < 7 or len(parts) % 2 != 1 or parts[0] not in ('0', '1'):
            raise ValueError(f'잘못된 segmentation 라벨: {label}')
          if any(not 0 <= float(v) <= 1 for v in parts[1:]):
            raise ValueError(f'라벨 범위 오류: {label}')
          counts[int(parts[0])] += 1
        n += 1
        pending.extend(((img, data / 'images' / split / img.name),
                        (label, data / 'labels' / split / label.name)))
    if not all(counts.values()):
      raise RuntimeError(f'{split} 클래스 누락: {counts}')
    print(f'{split}: {n} images, {negatives} negative images, {counts}')
  # Do not overwrite a manually changed v4 dataset.
  if data.exists():
    for src, dst in pending:
      if not dst.is_file() or src.read_bytes() != dst.read_bytes():
        raise FileExistsError(f'기존 v4 데이터가 다릅니다. 폴더를 백업하세요: {dst}')
    for split in ('train', 'val'):
      for kind, pattern in (('images', '*.jpg'), ('labels', '*.txt')):
        expected = {dst for _, dst in pending if dst.parent == data / kind / split}
        if set((data / kind / split).glob(pattern)) != expected:
          raise FileExistsError(f'기존 v4 데이터에 추가 파일이 있습니다: {data / kind / split}')
  else:
    for src, dst in pending:
      dst.parent.mkdir(parents=True, exist_ok=True)
      shutil.copy2(src, dst)
  local = data / 'data_local.yaml'
  local.write_text(yaml.safe_dump(config, sort_keys=False), encoding='utf-8')
  return local


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument('--device', default='0')
  parser.add_argument('--epochs', type=int, default=80)
  parser.add_argument('--batch', type=int, default=4)
  parser.add_argument('--prepare-only', action='store_true')
  args = parser.parse_args()
  base = Path(__file__).resolve().parent
  run = base / 'runs' / 'obstacle_v4'
  if not args.prepare_only and run.exists():
    raise FileExistsError(f'기존 결과 폴더를 백업하세요: {run}')
  local = prepare_dataset(base)
  if args.prepare_only:
    print('데이터 준비 완료:', local)
    return
  weights = base / 'runs' / 'obstacle_v3' / 'weights' / 'best.pt'
  if not weights.is_file():
    raise FileNotFoundError(f'기존 obstacle_v3 가중치 없음: {weights}')
  from ultralytics import YOLO
  model = YOLO(str(weights))
  if model.task != 'segment' or model.names != CLASSES:
    raise ValueError('기존 obstacle_v3 모델 종류/클래스 불일치')
  model.train(data=str(local), epochs=args.epochs, imgsz=512, batch=args.batch,
              device=int(args.device) if args.device.isdigit() else args.device,
              workers=0, amp=False, mosaic=0., fliplr=0., flipud=0.,
              degrees=0., perspective=0., project=str(base / 'runs'), name='obstacle_v4',
              exist_ok=False, seed=0)
  print('새 모델:', model.trainer.save_dir / 'weights' / 'best.pt')


if __name__ == '__main__':
  main()
