"""Build the labeled R19 set locally from the original 1280x720, 30 fps clip."""
import argparse
from pathlib import Path
import random
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]
VIDEO = 'r19_r21.mp4'
# Time in seconds, centers on 320x180 reference. Optional custom width and height.
def boxes(rocks=(), pillars=(), flames=()):
  out = []
  for cls,(items,size) in enumerate(((rocks,(23,31)),(pillars,(34,40)),(flames,(13,14)))):
    for x,y,*wh in items:
      out.append((cls,x,y,*(wh or size)))
  return out


BOXES = {
  4: boxes([],[(86,99),(235,99)],[(111,9),(207,9)]),
  5: boxes([],[(85,109),(237,109)],[(111,19),(207,19)]),
  6: boxes([],[(82,48),(197,47)]),
  7: boxes([],[(114,20)]),
  7.5: boxes([(250,135)],[(314,158)]),
  8: boxes([(6,83),(236,89)],[(307,105)]),
  8.5: boxes([(201,59)],[(260,72)]),
  9: boxes([(156,54)],[(215,65)]),
  9.5: boxes([(106,56)],[(163,67)],[(283,62)]),
  10: boxes([(73,38)],[(123,49),(108,165,42,48)],[(234,41),(260,138)]),
  10.5: boxes([(23,25)],[(74,41),(33,161,42,48)],[(184,37),(193,135)]),
  11: boxes([],[(104,15),(76,118)],[(197,15),(209,87)]),
  11.5: boxes([(91,22)],[(138,29),(130,134)],[(241,23),(267,103)]),
  12: boxes([(126,31)],[(177,37),(187,151)],[(290,30)]),
  12.5: boxes([(164,38),(9,135)],[(220,46)]),
  18: boxes([],[(88,82),(230,82)]),
  18.5: boxes([],[(96,44),(222,44)]),
  19: boxes([(139,153,27,39)],[(104,11),(214,11)]),
  19.5: boxes([(143,112,26,37)]),
  20: boxes([(143,112,26,37)]),
  21: boxes([(105,111,27,37)]),
  22: boxes([(239,115,26,35)]),
  22.5: boxes([(221,77),(2,75)],[(290,86)]),
  23: boxes([(215,42),(72,142,30,41),(9,36)],[(273,48)]),
  23.5: boxes([(194,17),(61,100)],[(244,23),(280,121,40,46)]),
  24: boxes([(150,16),(10,96)],[(202,21),(218,119,40,46)],[(307,13)]),
  24.5: boxes([(111,24)],[(160,29),(157,137,40,46)],[(267,24),(301,108)]),
  25: boxes([(70,27)],[(114,36),(96,146,40,46)],[(222,30),(239,115)]),
  25.5: boxes([(25,30)],[(68,43),(15,153,40,46)],[(180,41),(186,139)]),
  25.6: boxes([(2,32)],[(51,44)],[(171,34),(174,148)]),
  26.6: [],
}
PHOTOS = [
  boxes([(149,131,26,40)]),
  boxes([(86,133,30,41),(222,35,24,33)],[(282,45)]),
  boxes([(66,32,23,24)],[(111,36,30,35),(94,148,44,49)],[(218,29),(238,117)]),
]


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


def save(folder,split,name,image,items,rng):
  import cv2
  labels = []
  for cls,x,y,w,h in items:
    l,r = max(0,x-w/2),min(320,x+w/2)
    t,b = max(0,y-h/2),min(180,y+h/2)
    labels.append(f'{cls} {(l+r)/640:.6f} {(t+b)/360:.6f} {(r-l)/320:.6f} {(b-t)/180:.6f}')
  variants = [image]
  if split=='train' and items:
    # Cover a strip of each object, preserving its full visible-frame box.
    for patch in (image[306:340,550:732],image[338:400,914:980],image[8:55,230:405]):
      aug = image.copy()
      for cls,x,y,w,h in items:
        pw,ph = min(int(w*4),patch.shape[1]),min(int(h*1.35),patch.shape[0])
        u = max(0,min(1280-pw,round(4*x-pw/2)))
        v = max(0,min(720-ph,round(4*y-ph/2+rng.uniform(-h,h))))
        roi = aug[v:v+ph,u:u+pw]
        roi[:] = cv2.addWeighted(roi,.25,cv2.resize(patch,(pw,ph)),.75,0)
      variants.append(aug)
  for j,variant in enumerate(variants):
    stem = f'{name}_{j}'
    ok,buf = cv2.imencode('.jpg',cv2.resize(variant,(640,360),interpolation=cv2.INTER_AREA))
    if not ok:
      raise IOError(stem)
    (folder/'images'/split/(stem+'.jpg')).write_bytes(buf.tobytes())
    (folder/'labels'/split/(stem+'.txt')).write_text('\n'.join(labels),encoding='utf-8')


def prepare(video, folder):
  import cv2
  if not video.is_file() or video.stat().st_size != 11033102:
    raise ValueError('원본 영상이 필요합니다: '+VIDEO)
  cap = cv2.VideoCapture(str(video))
  rng = random.Random(19)
  for split in ('train','val'):
    for kind in ('images','labels'):
      (folder/kind/split).mkdir(parents=True,exist_ok=True)
  try:
    if abs(cap.get(cv2.CAP_PROP_FPS)-30)>.01 or int(cap.get(cv2.CAP_PROP_FRAME_COUNT))!=869:
      raise ValueError('영상 프레임 정보 불일치')
    samples = {round(t*30): labels for t,labels in BOXES.items()}
    for frame in range(max(samples)+1):
      ok, image = cap.read()
      if not ok or image.shape[:2] != (720,1280):
        raise ValueError(f'영상 읽기 실패: {frame}')
      if frame not in samples:
        continue
      split = 'val' if frame in (240,300,315,630) else 'train'
      save(folder,split,str(frame),image,samples[frame],rng)
    import numpy as np
    for i,labels in enumerate(PHOTOS,1):
      photo = video.with_name(f'pic_{i}.png')
      if photo.is_file():
        image = cv2.imdecode(np.frombuffer(photo.read_bytes(),np.uint8),cv2.IMREAD_COLOR)
        save(folder,'train',photo.stem,cv2.resize(image,(1280,720)),labels,rng)
  finally:
    cap.release()
  data = folder/'data.yaml'
  data.write_text(f'path: {folder.as_posix()}\ntrain: images/train\nval: images/val\nnames: [purple_rock, stone_pillar, torch]\n',encoding='utf-8')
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
  work = ROOT/'r19_exit_training'
  data = prepare(video,work/'dataset')
  model = YOLO(str(ROOT/'yolo26n.pt'))
  model.train(data=str(data),project=str(work/'runs'),name='fit',epochs=args.epochs,
              device=args.device,batch=args.batch,imgsz=640,workers=0,seed=19,
              mosaic=.3,scale=.25,translate=.1,fliplr=.5,patience=0)
  best = Path(model.trainer.best)
  dest = ROOT/'dungeons'/'dungeon_01'/'models'/'r19_exit.pt'
  with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as f:
    tmp = Path(f.name)
  try:
    shutil.copyfile(best,tmp)
    tmp.replace(dest)
  finally:
    tmp.unlink(missing_ok=True)
  print('R19 → R21 모델 적용 완료:',dest)


if __name__=='__main__':
  main()
