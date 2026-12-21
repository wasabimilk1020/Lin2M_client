"""Fine-tune the shared floor detector with J02 close-up and clipped patterns."""
import argparse
import json
import subprocess
import tempfile
from shutil import copyfile

import imageio_ffmpeg
from pathlib import Path

import yaml
from ultralytics import YOLO


def extract_close_frames(video, data_dir):
  manifest = json.loads((data_dir / 'j02_close_20261221.json').read_text(encoding='utf-8'))
  with tempfile.TemporaryDirectory() as temp:
    subprocess.run([
      imageio_ffmpeg.get_ffmpeg_exe(), '-hide_banner', '-loglevel', 'error',
      '-i', str(video), '-vf', 'fps=2', str(Path(temp) / '%03d.jpg')
    ], check=True)
    for entry in manifest:
      split = entry['split']
      frame = 1 + entry['time_ms'] // 500
      name = entry['image']
      copyfile(Path(temp) / f'{frame:03d}.jpg', data_dir / 'images' / split / name)
      bounds = entry['bbox']
      if bounds is None:
        line = ''
      else:
        x1, y1, x2, y2 = bounds
        line = f'0 {(x1+x2)/2560:.6f} {(y1+y2)/1440:.6f} {(x2-x1)/1280:.6f} {(y2-y1)/720:.6f}\n'
      (data_dir / 'labels' / split / Path(name).with_suffix('.txt')).write_text(line, encoding='utf-8')


def main():
  base = Path(__file__).resolve().parent
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument('--video', type=Path, help='Original 1280x720 J02 recording for the supplied label manifest')
  parser.add_argument('--device', default='0')
  parser.add_argument('--epochs', type=int, default=10)
  parser.add_argument('--batch', type=int, default=8)
  parser.add_argument('--weights', type=Path, default=base / 'runs' / 'floor_pattern_v7' / 'weights' / 'best.pt')
  parser.add_argument('--name', default='floor_pattern_v9_retrain')
  args = parser.parse_args()
  if not args.weights.is_file():
    raise FileNotFoundError(args.weights)
  data_dir = base / 'dataset' / 'floor_pattern'
  if args.video is not None:
    extract_close_frames(args.video, data_dir)
  for split, minimum in (('train', 21), ('val', 4)):
    images = data_dir / 'images' / split
    labels = data_dir / 'labels' / split
    files = list(images.glob('*.jpg'))
    if not any(p.name.startswith('frame_') for p in files):
      raise RuntimeError(f'기존 학습 데이터 없음: {images}')
    if sum(p.name.startswith('j02_close_20261221_') for p in files) < minimum:
      raise RuntimeError(f'J02 확대 문양 데이터 누락: {images}')
    if any(not (labels / (p.stem + '.txt')).is_file() for p in files):
      raise RuntimeError(f'라벨 누락: {labels}')
  run_dir = base / 'runs' / args.name
  if run_dir.exists():
    raise FileExistsError(run_dir)
  config = yaml.safe_load((data_dir / 'data.yaml').read_text(encoding='utf-8'))
  config['path'] = data_dir.as_posix()
  data_file = data_dir / 'data_local_v9.yaml'
  data_file.write_text(yaml.safe_dump(config, sort_keys=False), encoding='utf-8')
  model = YOLO(str(args.weights))
  model.train(
    data=str(data_file), epochs=args.epochs, imgsz=512, batch=args.batch,
    device=int(args.device) if args.device.isdigit() else args.device,
    workers=0, amp=False, optimizer='AdamW', lr0=.0015, lrf=.1, warmup_epochs=1,
    mosaic=0., fliplr=0., flipud=0., translate=.05, scale=.12,
    hsv_h=.01, hsv_s=.35, hsv_v=.25, project=str(base / 'runs'),
    name=args.name, exist_ok=False, seed=0, save_period=2, plots=False
  )
  print('새 모델 후보:', model.trainer.save_dir / 'weights' / 'last.pt')


if __name__ == '__main__':
  main()
