import argparse
from pathlib import Path
from ..paths import ROOT, RUNS

import yaml
from ultralytics import YOLO


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument('--device', default='0')
  parser.add_argument('--epochs', type=int, default=60)
  parser.add_argument('--batch', type=int, default=1)
  args = parser.parse_args()

  base = Path(__file__).resolve().parent
  data_dir = base / 'dataset' / 'corridor_entrance_v5'
  run_dir = RUNS / 'corridor_entrance_v5'
  if run_dir.exists():
    raise FileExistsError(f'기존 v5 결과 폴더를 다른 이름으로 백업하세요: {run_dir}')

  for split in ('train', 'val'):
    images = sorted((data_dir / 'images' / split).glob('*.jpg'))
    labels = [data_dir / 'labels' / split / (p.stem + '.txt') for p in images]
    if not images or any(not p.is_file() for p in labels):
      raise RuntimeError(f'{split} 이미지 또는 라벨 누락: {data_dir}')
    positives = sum(bool(p.read_text(encoding='utf-8').strip()) for p in labels)
    if not positives:
      raise RuntimeError(f'{split} 통로 라벨 없음')
    print(f'{split}: {len(images)} images, {positives} positives')

  config = yaml.safe_load((data_dir / 'data.yaml').read_text(encoding='utf-8'))
  config['path'] = data_dir.as_posix()
  data_file = data_dir / 'data_local.yaml'
  data_file.write_text(yaml.safe_dump(config, sort_keys=False), encoding='utf-8')

  weights = next((p for p in (base / 'yolo26n.pt', ROOT / 'yolo26n.pt', Path.cwd() / 'yolo26n.pt') if p.is_file()), None)
  model = YOLO(str(weights) if weights else 'yolo26n.pt')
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
    project=str(RUNS),
    name='corridor_entrance_v5',
    exist_ok=False,
    seed=0
  )
  print('새 모델:', model.trainer.save_dir / 'weights' / 'best.pt')


if __name__ == '__main__':
  main()
