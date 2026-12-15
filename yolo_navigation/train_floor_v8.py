import argparse
from pathlib import Path

import yaml
from ultralytics import YOLO


def main():
  base = Path(__file__).resolve().parent
  parser = argparse.ArgumentParser()
  parser.add_argument('--device', default='0')
  parser.add_argument('--epochs', type=int, default=30)
  parser.add_argument('--batch', type=int, default=1)
  parser.add_argument('--weights', default=str(base / 'runs' / 'floor_pattern_v7' / 'weights' / 'best.pt'))
  args = parser.parse_args()

  data_dir = base / 'dataset' / 'floor_pattern'
  run_dir = base / 'runs' / 'floor_pattern_v8'
  if run_dir.exists():
    raise FileExistsError(f'기존 v8 결과 폴더를 다른 이름으로 백업하세요: {run_dir}')
  if not Path(args.weights).is_file():
    raise FileNotFoundError(args.weights)

  for split in ('train', 'val'):
    images = data_dir / 'images' / split
    labels = data_dir / 'labels' / split
    files = list(images.glob('*.jpg'))
    for prefix in ('frame_', 'j01_v2_', 'j01_v3_'):
      if not any(p.name.startswith(prefix) for p in files):
        raise RuntimeError(f'기존 학습 데이터 없음: {images}, {prefix}')
    if any(not (labels / (p.stem + '.txt')).is_file() for p in files):
      raise RuntimeError(f'라벨 누락: {labels}')
    if split == 'train':
      added = [p for p in files if p.name.startswith('j02_v5_')]
      if not added or any(not (labels / (p.stem + '.txt')).read_text(encoding='utf-8').strip() for p in added):
        raise RuntimeError('J02 학습 이미지 또는 라벨 누락')
      added_v6 = [p for p in files if p.name.startswith('j02_v6_')]
      if len(added_v6) < 7 or any(not (labels / (p.stem + '.txt')).read_text(encoding='utf-8').strip() for p in added_v6):
        raise RuntimeError('J02 v6 학습 이미지 또는 라벨 누락')
      for n in range(39, 43):
        name = f'negative_magic_20261215_101416_{n:04d}'
        if not (images / (name + '.jpg')).is_file():
          raise FileNotFoundError(images / (name + '.jpg'))
        if (labels / (name + '.txt')).read_text(encoding='utf-8').strip():
          raise RuntimeError(f'Negative Sample 라벨은 비어 있어야 합니다: {name}')
    added_v7 = [p for p in files if p.name.startswith('j02_v7_')]
    expected = 13 if split == 'train' else 4
    if len(added_v7) < expected:
      raise RuntimeError(f'J02 v7 {split} 데이터 누락: {len(added_v7)} / {expected}')
    for p in added_v7:
      label = (labels / (p.stem + '.txt')).read_text(encoding='utf-8').strip()
      negative = p.stem in ('j02_v7_video_016600ms', 'j02_v7_video_017000ms',
                            'j02_v7_debug_131121_0001')
      if bool(label) == negative:
        raise RuntimeError(f'J02 v7 라벨 불일치: {p.name}')
    added_v8 = [p for p in files if p.name.startswith('j03_v8_')]
    expected_v8 = 10 if split == 'train' else 3
    if len(added_v8) < expected_v8:
      raise RuntimeError(f'J03 v8 {split} 데이터 누락: {len(added_v8)} / {expected_v8}')
    for p in added_v8:
      label = (labels / (p.stem + '.txt')).read_text(encoding='utf-8').strip()
      negative = p.stem in ('j03_v8_video_006000ms', 'j03_v8_video_018000ms')
      if bool(label) == negative:
        raise RuntimeError(f'J03 v8 라벨 불일치: {p.name}')
    print(f'{split}: {len(files)} images (J02 v7: {len(added_v7)}, J03 v8: {len(added_v8)})')

  config = yaml.safe_load((data_dir / 'data.yaml').read_text(encoding='utf-8'))
  config['path'] = data_dir.as_posix()
  data_file = data_dir / 'data_local_v8.yaml'
  data_file.write_text(yaml.safe_dump(config, sort_keys=False), encoding='utf-8')

  model = YOLO(str(args.weights))
  model.train(
    data=str(data_file),
    epochs=args.epochs,
    imgsz=512,
    batch=args.batch,
    device=int(args.device) if args.device.isdigit() else args.device,
    workers=0,
    amp=False,
    mosaic=0.0,
    fliplr=0.0,
    flipud=0.0,
    project=str(base / 'runs'),
    name='floor_pattern_v8',
    exist_ok=False,
    seed=0
  )
  print('새 모델:', model.trainer.save_dir / 'weights' / 'best.pt')


if __name__ == '__main__':
  main()
