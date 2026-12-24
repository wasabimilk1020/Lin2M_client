"""python -m dungeons.dungeon_01.training.train_route_landmarks path/to/Lineage2M_qniuI9FshW.mp4"""
import argparse
import json
import random
import shutil
import tempfile
from pathlib import Path

from ..paths import TRAINING
from ..navigation.route_landmarks import NAMES, WEIGHTS

# Seconds in the unedited recording. Mark the bowl, not the moving flame.
GATES = {
  32: [(315,173,106),(1020,173,106)], 40: [(274,548,84),(795,548,84)],
  47: [(1030,110,115)], 60: [(490,197,114),(1180,197,114)],
  62: [(555,125,122)], 64: [(310,130,114),(1050,137,114)],
  67: [(348,80,124),(1105,80,124)], 68: [(350,86,118),(1110,88,118)],
  70: [(345,555,85),(876,555,85)], 74: [(395,390,68),(894,390,68)]
}
# Only supervise the hub: clipping the outer polygon must not move the target.
HUBS = {
  88:(640,178), 90:(410,425), 94.667:(790,430), 95:(736,445),
  96:(550,465), 97:(415,300), 98:(273,210), 99:(444,277),
  100:(575,406), 101.333:(642,405), 102:(775,415), 105:(960,370),
  106:(772,330), 107:(640,245), 108:(645,370), 109:(647,315), 110:(640,145)
}
VALIDATION = {40, 64, 97, 105, 109, 44}


def prepare(video, root):
  import cv2
  rng = random.Random(42)
  cap = cv2.VideoCapture(str(video))
  samples = {t: [(0,x,y,w,round(w*.68)) for x,y,w in group] for t,group in GATES.items()}
  samples.update({t: [(1,x,y,160,120)] for t,(x,y) in HUBS.items()})
  samples.update({t: [] for t in (36,44,48,56,82,86)})
  try:
    fps = cap.get(cv2.CAP_PROP_FPS)
    size = tuple(int(cap.get(k)) for k in (cv2.CAP_PROP_FRAME_WIDTH,cv2.CAP_PROP_FRAME_HEIGHT))
    if size != (1280,720) or abs(fps-30) > .1 or abs(cap.get(cv2.CAP_PROP_FRAME_COUNT)/fps-111.5) > .6:
      raise ValueError('편집하지 않은 Lineage2M_qniuI9FshW.mp4 필요')
    for t,items in sorted(samples.items()):
      split = 'val' if t in VALIDATION else 'train'
      cap.set(cv2.CAP_PROP_POS_FRAMES, round(t*fps))
      ok, frame = cap.read()
      if not ok:
        raise IOError(f'{t}s 프레임 읽기 실패')
      labels = []
      preview = frame.copy()
      for cls,x,y,w,h in items:
        labels.append(f'{cls} {x/1280} {y/720} {w/1280} {h/720}')
        cv2.rectangle(preview,(x-w//2,y-h//2),(x+w//2,y+h//2),(0,255,0),2)
      def save(folder, name, image):
        folder.mkdir(parents=True,exist_ok=True)
        cv2.imencode('.jpg',image)[1].tofile(str(folder/name))
      save(root/'preview', f'{t}.jpg', preview)
      variants = [frame]
      if split == 'train' and t in HUBS:
        x,y = HUBS[t]
        for shade in (15,230):
          img = frame.copy()
          a,b = x+rng.randint(-80,10),y+rng.randint(-60,0)
          patch = img[b:b+85,a:a+80]
          patch[:] = patch*.35 + shade*.65
          variants.append(img)
      for i,img in enumerate(variants):
        stem = f'{t}_{i}'
        save(root/'images'/split, stem+'.jpg', img)
        directory = root/'labels'/split
        directory.mkdir(parents=True,exist_ok=True)
        (directory/(stem+'.txt')).write_text('\n'.join(labels),encoding='utf8')
  finally:
    cap.release()
  data = root/'data.yaml'
  data.write_text(json.dumps(dict(path=root.as_posix(),train='images/train',
                                  val='images/val',names=NAMES)),encoding='utf8')
  return data


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument('video',type=Path)
  parser.add_argument('--prepare-only',action='store_true')
  parser.add_argument('--base',default='yolo26n.pt')
  parser.add_argument('--device',default='0')
  args = parser.parse_args()
  root = Path(tempfile.mkdtemp(prefix='landmarks_',dir=str(TRAINING))).resolve()
  print('Preview:',root/'preview')
  data = prepare(args.video,root)
  if args.prepare_only:
    return
  from ultralytics import YOLO
  net = YOLO(args.base)
  net.train(data=str(data),device=args.device,epochs=100,imgsz=640,batch=4,
            workers=0,amp=False,project=str(root),name='fit',mosaic=0.,
            translate=.12,scale=.15,hsv_v=.35,fliplr=.5)
  tmp = WEIGHTS.with_suffix('.tmp')
  shutil.copyfile(net.trainer.best,tmp)
  tmp.replace(WEIGHTS)
  print('Installed:',WEIGHTS)


if __name__ == '__main__':
  main()
