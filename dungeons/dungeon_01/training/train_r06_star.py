"""Reproduce the wider R06 star model from Lineage2M_utNabMyhwB.mp4."""
import argparse
import json
import random
import subprocess
import tempfile
from pathlib import Path

from ..paths import TRAINING
from ..navigation.route_landmarks import NAMES, R06_WEIGHTS, WEIGHTS

# Frame numbers in the 1 fps extraction of the original 42.33 s recording.
# Keep the hub-centered box; include nearby radial features, not the whole star.
CENTERS = {
  7:(407,325), 8:(643,332), 9:(717,312),
  12:(574,410), 13:(571,408), 15:(570,406), 17:(573,408),
  18:(508,433), 19:(480,394), 20:(704,436),
  28:(640,395), 29:(452,433), 33:(444,445), 34:(484,366),
  36:(580,405), 38:(575,404), 39:(635,374),
  40:(619,290), 41:(639,401), 42:(600,412)
}
VALIDATION = {18,20,33,34,39,40}
NEGATIVE = {3,4,24,25,26}
WIDTH, HEIGHT = 320, 240


def prepare(video, root):
  import cv2
  import numpy as np

  cap = cv2.VideoCapture(str(video))
  try:
    fps = cap.get(cv2.CAP_PROP_FPS)
    size = tuple(int(cap.get(k)) for k in (cv2.CAP_PROP_FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT))
    if size != (1280,720) or abs(fps-30) > .1 or abs(cap.get(cv2.CAP_PROP_FRAME_COUNT)/fps-42.333) > .5:
      raise ValueError('편집하지 않은 Lineage2M_utNabMyhwB.mp4 필요')
  finally:
    cap.release()

  frames = root/'frames'
  frames.mkdir()
  subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-i',str(video),
                  '-vf','fps=1',str(frames/'%03d.jpg')],check=True)
  data = root/'dataset'
  rng = random.Random(42)
  for n in sorted(set(CENTERS)|NEGATIVE):
    img = cv2.imdecode(np.fromfile(str(frames/f'{n:03d}.jpg'),dtype=np.uint8),cv2.IMREAD_COLOR)
    if img is None:
      raise IOError(f'{n} 프레임 읽기 실패')
    split = 'val' if n in VALIDATION else 'train'
    label = ''
    variants = [img]
    if n in CENTERS:
      x,y = CENTERS[n]
      label = f'1 {x/1280:.8f} {y/720:.8f} {WIDTH/1280:.8f} {HEIGHT/720:.8f}\n'
      preview = img.copy()
      cv2.rectangle(preview,(x-WIDTH//2,y-HEIGHT//2),(x+WIDTH//2,y+HEIGHT//2),(0,255,0),2)
      (root/'preview').mkdir(exist_ok=True)
      cv2.imencode('.jpg',preview)[1].tofile(str(root/'preview'/f'{n:03d}.jpg'))
      if split == 'train':
        # Hide nameplate and portions of the hub in two independent variants.
        for i in range(2):
          v = img.copy()
          if i == 0:
            xx,yy = 540+rng.randint(-15,15),308+rng.randint(-8,8)
            ww,hh = 210,45
          else:
            xx,yy = x+rng.randint(-55,10),y+rng.randint(-50,5)
            ww,hh = 90,70
          roi = v[yy:yy+hh,xx:xx+ww]
          shade = rng.randint(10,100)
          roi[:] = np.clip(roi.astype(np.float32)*.25+shade*.75,0,255).astype(np.uint8)
          variants.append(v)
    for i,v in enumerate(variants):
      for folder in ('images','labels'):
        (data/folder/split).mkdir(parents=True,exist_ok=True)
      stem = f'{n:03d}_{i}'
      cv2.imencode('.jpg',v)[1].tofile(str(data/'images'/split/(stem+'.jpg')))
      (data/'labels'/split/(stem+'.txt')).write_text(label,encoding='utf8')
  cfg = data/'data.yaml'
  cfg.write_text(json.dumps(dict(path=data.as_posix(),train='images/train',
                                 val='images/val',names=NAMES)),encoding='utf8')
  return cfg


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument('video',type=Path)
  parser.add_argument('--prepare-only',action='store_true')
  parser.add_argument('--base',type=Path,default=WEIGHTS)
  parser.add_argument('--device',default='cpu')
  parser.add_argument('--epochs',type=int,default=30)
  args = parser.parse_args()
  root = Path(tempfile.mkdtemp(prefix='r06_star_',dir=str(TRAINING))).resolve()
  print('Preview:',root/'preview')
  data = prepare(args.video,root)
  if args.prepare_only:
    return
  from ultralytics import YOLO
  net = YOLO(str(args.base))
  net.train(data=str(data),device=args.device,epochs=args.epochs,imgsz=640,batch=4,
            workers=0,amp=False,project=str(root),name='fit',mosaic=0.,translate=.16,
            scale=.16,hsv_v=.35,fliplr=0.,freeze=10,patience=10,plots=False,
            cache=True,save_period=5,optimizer='AdamW',lr0=.002,verbose=False)
  # The final checkpoint passed the runtime 0.4-confidence and center tests
  # on the previous failure screenshots; keep both checkpoints for comparison.
  print('Final checkpoint:',net.trainer.last)
  print('Best validation checkpoint:',net.trainer.best)
  print('After validating, copy the chosen checkpoint to:',R06_WEIGHTS)


if __name__ == '__main__':
  main()
