import argparse
from pathlib import Path

import yaml
from ultralytics import YOLO

BASE = Path(__file__).resolve().parent
DATA_DIR = BASE / 'dataset' / 'walkable_v1'
RUN_DIR = BASE / 'runs' / 'walkable_v1'


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument('--device', default='0')
  parser.add_argument('--epochs', type=int, default=60)
  parser.add_argument('--batch', type=int, default=1)
  args = parser.parse_args()

  if RUN_DIR.exists():
    raise FileExistsError(f'기존 결과 폴더를 백업하세요: {RUN_DIR}')

  for split in ('train', 'val'):
    images = sorted((DATA_DIR / 'images' / split).glob('*.jpg'))
    if not images:
      raise RuntimeError(f'{split} 이미지 없음')
    for image in images:
      label = DATA_DIR / 'labels' / split / (image.stem + '.txt')
      rows = label.read_text(encoding='utf-8').splitlines()
      if not rows:
        raise ValueError(f'빈 마스크: {label}')
      for row in rows:
        cls, *coords = row.split()
        if cls != '0' or len(coords) < 6 or len(coords) % 2 or not all(0 <= float(x) <= 1 for x in coords):
          raise ValueError(f'잘못된 마스크 라벨: {label}')
    print(f'{split}: {len(images)} images')

  config = yaml.safe_load((DATA_DIR / 'data.yaml').read_text(encoding='utf-8'))
  config['path'] = DATA_DIR.as_posix()
  data_file = DATA_DIR / 'data_local.yaml'
  data_file.write_text(yaml.safe_dump(config, sort_keys=False), encoding='utf-8')

  weights = next((p for p in (BASE / 'yolo26n-seg.pt', BASE.parent / 'yolo26n-seg.pt') if p.is_file()), None)
  model = YOLO(str(weights) if weights else 'yolo26n-seg.pt')
  model.train(
    data=str(data_file),
    epochs=args.epochs,
    imgsz=512,
    batch=args.batch,
    nbs=8,
    device=int(args.device) if args.device.isdigit() else args.device,
    workers=0,
    amp=False,
    mosaic=0.0,
    fliplr=0.0,
    flipud=0.0,
    translate=0.0,
    scale=0.0,
    project=str(BASE / 'runs'),
    name='walkable_v1',
    exist_ok=False,
    seed=0
  )
  print('새 모델:', model.trainer.save_dir / 'weights' / 'best.pt')


if __name__ == '__main__':
  main()
