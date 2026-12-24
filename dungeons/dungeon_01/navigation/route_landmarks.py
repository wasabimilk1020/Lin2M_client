"""Optional J02 gate and R06 star hub model. Coordinates are 1280x720."""
from functools import lru_cache
from waypoint_navigation import dungeon_paths as data_paths
from ..paths import MODELS
import time

from yolo_navigation.scan_timing import predict

WEIGHTS = MODELS / 'route_landmarks.pt'
R06_WEIGHTS = WEIGHTS.with_name('r06_star_wide.pt')
# New label width 320px vs. old 160px; preserve the normalized arrival tolerance.
R06_WIDTH_SCALE = 2.5
NAMES = ('j02_brazier', 'r06_star_hub')


def weight_path(r06=False):
  return data_paths.MODELS / (R06_WEIGHTS if r06 else WEIGHTS).name


@lru_cache(maxsize=2)
def model(device, r06=False):
  from ultralytics import YOLO
  weights = weight_path(r06)
  net = YOLO(str(weights))
  if [net.names[i] for i in range(len(net.names))] != list(NAMES):
    raise ValueError(f'{weights.name} 클래스 불일치')
  return net


def boxes(frame, cls, device=0, timing=None):
  started = time.monotonic()
  net = model(device, r06=cls == 1)
  result = predict(net, timing, started=started, source=frame, device=device, imgsz=640, conf=.4,
                   classes=[cls], verbose=False)
  return result.boxes.data.cpu().tolist()


def gate_x(rows):
  if len(rows) != 2:
    return None
  left, right = sorted(rows)
  x, y = [(a+c)/2 for a,b,c,d,*_ in (left,right)], [(b+d)/2 for a,b,c,d,*_ in (left,right)]
  if abs(y[0]-y[1]) > 55 or not 390 <= x[1]-x[0] <= 860:
    return None
  return sum(x)/2


def star(rows):
  if len(rows) != 1:
    return None
  x1,y1,x2,y2,score,_ = rows[0]
  if min(x1,y1,1280-x2,720-y2) < 3:
    return None
  return {'ref':NAMES[1], 'center':[(x1+x2)/2,(y1+y2)/2],
          'confidence':score, 'points':[], 'width':R06_WIDTH_SCALE*(x2-x1),
          'boxes':[{'rect':list(map(int,(x1,y1,x2,y2))),
                    'label':f'R06 HUB {score:.2f}', 'color':'#60cfff'}]}
