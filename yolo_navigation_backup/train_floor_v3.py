import argparse
from pathlib import Path

import yaml
from ultralytics import YOLO


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument('--device', default='0')
  parser.add_argument('--epochs', type=int, default=30)
  parser.add_argument('--batch', type=int, default=1)
  args = parser.parse_args()

  base = Path(__file__).resolve().parent
  data_dir = base / 'dataset' / 'floor_pattern'
  weights = base / 'runs' / 'floor_pattern_v2' / 'weights' / 'best.pt'
  if not weights.is_file():
    raise FileNotFoundError(f'기존 학습 모델 없음: {weights}')

  for split in ('train', 'val'):
    images = data_dir / 'images' / split
    labels = data_dir / 'labels' / split
    files = list(images.glob('*.jpg'))
    if not any(p.name.startswith('frame_') for p in files):
      raise RuntimeError(f'기존 학습 데이터 없음: {images}')
    if not any(p.name.startswith('j01_v2_') for p in files):
      raise RuntimeError(f'J01 추가 데이터 없음: {images}')
    if not any(p.name.startswith('j01_v3_') for p in files):
      raise RuntimeError(f'J01 v3 추가 데이터 없음: {images}')
    if any(not (labels / (p.stem + '.txt')).is_file() for p in files):
      raise RuntimeError(f'라벨 누락: {labels}')
    print(f'{split}: {len(files)} images')

  config = yaml.safe_load((data_dir / 'data.yaml').read_text(encoding='utf-8'))
  config['path'] = data_dir.as_posix()
  data_file = data_dir / 'data_local_v3.yaml'
  data_file.write_text(yaml.safe_dump(config, sort_keys=False), encoding='utf-8')

  model = YOLO(str(weights))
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
    name='floor_pattern_v3',
    exist_ok=False,
    seed=0
  )
  print('새 모델:', model.trainer.save_dir / 'weights' / 'best.pt')


if __name__ == '__main__':
  main()
