import argparse
from pathlib import Path

from ultralytics import YOLO
import yaml


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument('--target', choices=['floor_pattern', 'corridor_entrance'], default='floor_pattern')
  parser.add_argument('--device', default='0')
  parser.add_argument('--epochs', type=int, default=30)
  parser.add_argument('--imgsz', type=int, default=512)
  parser.add_argument('--batch', type=int, default=1)
  args = parser.parse_args()

  base = Path(__file__).resolve().parent
  data_dir = base / 'dataset' / args.target
  config = yaml.safe_load((data_dir / 'data.yaml').read_text(encoding='utf-8'))
  config['path'] = data_dir.as_posix()
  data_file = data_dir / 'data_local.yaml'
  data_file.write_text(yaml.safe_dump(config, sort_keys=False), encoding='utf-8')

  weights = next((p for p in (base / 'yolo26n.pt', base.parent / 'yolo26n.pt', Path.cwd() / 'yolo26n.pt') if p.is_file()), None)
  model = YOLO(str(weights) if weights else 'yolo26n.pt')
  model.train(
    data=str(data_file),
    epochs=args.epochs,
    imgsz=args.imgsz,
    batch=args.batch,
    device=int(args.device) if args.device.isdigit() else args.device,
    workers=0,
    amp=False,
    mosaic=0.0,
    fliplr=0.0,
    flipud=0.0,
    project=str(base / 'runs'),
    name=args.target,
    seed=0
  )


if __name__ == '__main__':
  main()
