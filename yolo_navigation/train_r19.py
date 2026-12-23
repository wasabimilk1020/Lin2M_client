"""Build the labeled R19 set locally from the original 1280x720, 30 fps clip."""
import argparse
from pathlib import Path
import random
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]
VIDEO = 'Lineage2M_WR4118Ceye.mp4'
# Frame number / 6, then (center x, center y, width, height) on a 320x180 grid.
BOXES = {
  10: [], 15: [], 18: [], 19: [],
  20: [(266,45,36,39)], 21: [(239,47,35,37)],
  22: [(215,48,34,37)], 23: [(195,48,34,37)],
  24: [(174,48,33,37)], 25: [(153,48,33,37)],
  26: [(132,47,33,37)], 27: [(112,45,32,36)],
  28: [(92,53,33,36),(60,163,40,43)], 29: [(73,64,34,38)],
  30: [(54,67,36,38)], 31: [(35,77,39,39)],
  32: [(24,93,39,41)], 33: [(16,112,39,42)],
  35: [], 36: [],
  37: [(201,25,31,32),(312,25,33,32)],
  38: [(201,35,32,33),(312,35,34,33)],
  39: [(192,43,32,34),(310,43,35,34)],
  40: [(171,45,32,34),(295,45,36,34)],
  41: [(152,45,32,34),(276,45,35,34)],
  42: [(134,45,32,34),(258,45,34,34)],
  43: [(113,45,32,34),(236,45,34,34)],
  44: [(96,51,32,34),(224,51,34,34)],
  45: [(92,64,33,35),(228,64,34,35)],
  46: [(90,87,35,37),(231,87,37,37)],
  47: [(89,95,37,38),(232,95,38,38)],
  48: [(89,95,37,38),(232,95,38,38)],
  53: [(89,95,37,38),(232,95,38,38)],
  58: [(89,95,37,38),(232,95,38,38)],
  59: [(92,76,35,37),(229,76,36,37)],
  60: [(95,58,34,35),(225,58,34,35)],
  61: [(83,47,34,34),(211,47,34,34)],
  62: [(72,39,33,33),(193,39,33,33)],
  63: [(62,26,32,33),(178,26,32,33)],
  64: [(81,26,32,33),(198,26,32,33)],
  65: [(103,26,32,33),(219,26,32,33)],
  66: [(116,26,32,33),(232,26,32,33)],
  69: [], 70: [], 72: [],
  74: [(164,26,32,33),(278,26,33,33)],
  75: [(154,31,32,33),(277,31,34,33)],
  76: [(134,29,32,33),(253,29,34,33)],
  77: [(115,28,32,33),(234,28,33,33)],
  78: [(97,28,32,33),(215,28,33,33)],
  79: [(78,28,32,33),(196,28,33,33)],
  80: [(58,28,32,33),(177,28,33,33)],
  81: [(39,38,33,35),(162,38,33,35)],
  82: [(23,49,34,35),(149,49,34,35)],
  83: [(32,53,34,35),(161,53,34,35)],
  84: [(53,53,34,35),(182,53,34,35)],
  85: [(72,56,34,35),(203,56,34,35)],
  86: [(74,73,35,37),(211,73,36,37)],
  87: [(69,82,36,38),(211,82,37,38)],
  88: [(82,84,36,38),(224,84,37,38)],
  89: [(86,84,36,38),(228,84,37,38)],
  90: [(86,86,36,38),(228,86,37,38)],
  91: [(86,94,37,39),(230,94,38,39)],
  92: [(88,94,37,39),(232,94,38,39)],
  95: [(88,100,38,39),(233,100,39,39)],
  100: [(88,100,38,39),(233,100,39,39)]
}


def locate_video(path):
  if path:
    return Path(path)
  for folder in (ROOT, Path.home()/'Downloads', Path.home()/'Videos', Path.home()/'Desktop'):
    if (folder/VIDEO).is_file():
      return folder/VIDEO
  from tkinter import Tk, filedialog
  root = Tk()
  root.withdraw()
  try:
    return Path(filedialog.askopenfilename(title=VIDEO, filetypes=[('MP4','*.mp4')]))
  finally:
    root.destroy()


def prepare(video, folder):
  import cv2
  if not video.is_file() or video.stat().st_size != 7865534:
    raise ValueError('원본 영상이 필요합니다: '+VIDEO)
  cap = cv2.VideoCapture(str(video))
  rng = random.Random(19)
  for split in ('train','val'):
    for kind in ('images','labels'):
      (folder/kind/split).mkdir(parents=True,exist_ok=True)
  try:
    if abs(cap.get(cv2.CAP_PROP_FPS)-30)>.01 or int(cap.get(cv2.CAP_PROP_FRAME_COUNT))!=635:
      raise ValueError('영상 프레임 정보 불일치')
    for frame in range(max(BOXES)*6+1):
      ok, image = cap.read()
      if not ok or image.shape[:2] != (720,1280):
        raise ValueError(f'영상 읽기 실패: {frame}')
      i = frame//6
      if frame%6 or i not in BOXES:
        continue
      split = 'val' if 82<=i<=92 or i==70 else 'train'
      labels = []
      for x,y,w,h in BOXES[i]:
        l,r = max(0,x-w/2),min(320,x+w/2)
        t,b = max(0,y-h/2),min(180,y+h/2)
        labels.append(f'0 {(l+r)/640:.6f} {(t+b)/360:.6f} {(r-l)/320:.6f} {(b-t)/180:.6f}')
      variants = [image]
      if split=='train' and labels:
        # Copy real nameplate and HUD patches onto part of a pillar.
        for patch in (image[303:340,550:732],image[337:403,1008:1073]):
          aug = image.copy()
          x,y,w,h = rng.choice(BOXES[i])
          ph,pw = patch.shape[:2]
          u = max(0,min(1280-pw,int(4*x-pw/2+rng.uniform(-w,w))))
          v = max(0,min(720-ph,int(4*y-ph/2+rng.uniform(-h,h))))
          aug[v:v+ph,u:u+pw] = patch
          variants.append(aug)
      for j,variant in enumerate(variants):
        stem = f'{frame:04d}_{j}'
        encoded,buf = cv2.imencode('.jpg',cv2.resize(variant,(640,360),interpolation=cv2.INTER_AREA))
        if not encoded:
          raise IOError(stem)
        (folder/'images'/split/(stem+'.jpg')).write_bytes(buf.tobytes())
        (folder/'labels'/split/(stem+'.txt')).write_text('\n'.join(labels),encoding='utf-8')
  finally:
    cap.release()
  data = folder/'data.yaml'
  data.write_text(f'path: {folder.as_posix()}\ntrain: images/train\nval: images/val\nnames: [r19_pillar]\n',encoding='utf-8')
  return data


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument('--video')
  parser.add_argument('--epochs',type=int,default=100)
  parser.add_argument('--batch',type=int,default=8)
  parser.add_argument('--device',default='0')
  args = parser.parse_args()
  video = locate_video(args.video)
  from ultralytics import YOLO
  work = ROOT/'r19_training'
  data = prepare(video,work/'dataset')
  model = YOLO(str(ROOT/'yolo26n.pt'))
  model.train(data=str(data),project=str(work/'runs'),name='fit',epochs=args.epochs,
              device=args.device,batch=args.batch,imgsz=640,workers=0,seed=19,
              mosaic=.3,scale=.25,translate=.1,fliplr=.5,patience=0)
  best = Path(model.trainer.best)
  dest = ROOT/'dungeons'/'dungeon_01'/'models'/'r19_pillar.pt'
  with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as f:
    tmp = Path(f.name)
  try:
    shutil.copyfile(best,tmp)
    tmp.replace(dest)
  finally:
    tmp.unlink(missing_ok=True)
  print('R19 모델 적용 완료:',dest)


if __name__=='__main__':
  main()
