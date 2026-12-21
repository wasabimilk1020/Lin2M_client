"""R06 exit alignment on a 1280x720 frame."""
from itertools import combinations
from math import hypot
from pathlib import Path

import numpy as np

from .model_cache import load_model

WEIGHTS = Path(__file__).with_name('r06_torch.pt')
# Base mask, corridor duration, straight and WA pulse durations (milliseconds).
# W=1, A=2, D=8. Keep the base key down during diagonal pulses.
ROUTES = {
  'R12': (2, 6000, 260, 115),
  'R18': (1, 6500, 330, 170),
  'R07': (8, 10500, 10500, 0),
}


def events_for(target, initial=False):
  mask, duration, straight, diagonal = ROUTES[target]
  if initial:
    return [(0, mask), (4000, 0)]
  events = []
  for start in range(0, duration, straight + diagonal):
    events.append((start, mask))
    if diagonal and start + straight < duration:
      events.append((start + straight, 3))
  events.append((duration, 0))
  return events


def detect(frame, device=0):
  model = load_model(WEIGHTS, device)
  result = model.predict(source=frame, imgsz=640, conf=.35, device=device, verbose=False)[0]
  return result.boxes.data.cpu().tolist()


def gate(target, rows):
  centers = [((l+r)/2, (t+b)/2) for l,t,r,b,*_ in rows
             if min(l,t,1280-r,720-b) > 2]
  if len(centers) == 1:
    # Zero span marks a single torch for approach only.
    return (*centers[0], 0)
  matches = []
  for (x,y),(u,v) in combinations(sorted(centers), 2):
    dx, dy = u-x, v-y
    span = hypot(dx, dy)
    if not 115 <= span <= 360:
      continue
    # Perspective of each doorway in the fixed north-facing camera.
    if target == 'R12' and not (-1.85*dx <= dy <= -.55*dx):
      continue
    if target == 'R18' and abs(dy) > .32*dx:
      continue
    if target == 'R07' and dx > .48*abs(dy):
      continue
    # Detections cover flames. Aim lower, at the bases of the stands.
    matches.append(((x+u)/2, (y+v)/2 + .30*span, span))
  return matches[0] if len(matches) == 1 else None


def correction(pair, foot, right, forward):
  x,y,span = pair
  axes = np.column_stack((right,forward))
  lateral, ahead = np.linalg.solve(axes / np.linalg.norm(axes,axis=0), (x-foot[0],y-foot[1]))
  tolerance = max(20, .12*span)
  key = 'w' if ahead > tolerance else 's' if ahead < -tolerance else ''
  key += 'd' if lateral > tolerance else 'a' if lateral < -tolerance else ''
  if not key:
    return None
  return key, min(300, max(90, round(max(abs(lateral),abs(ahead))*1.5)))


def traverse(target, timed, observe, approach, adjust, wait, check):
  timed(target, True)
  in_zone = False
  misses = moves = map_moves = single_moves = 0
  previous = None
  for _ in range(60):
    check()
    pair = observe(target)
    if pair is not None and pair[2] == 0:
      previous = None
      if single_moves < 6 and adjust(target, pair):
        single_moves += 1
        misses = 0
        in_zone = False
        continue
      pair = None
    if pair is None:
      previous = None
      misses += 1
      if misses >= 3:
        if in_zone or map_moves >= 8:
          raise RuntimeError(target+' 입구 횃불 쌍 미검출')
        in_zone = not approach(target)
        map_moves += 1
        misses = 0
      else:
        wait(.2)
      continue
    misses = 0
    if previous is None or hypot(pair[0]-previous[0], pair[1]-previous[1]) > 30:
      previous = pair
      wait(.15)
      continue
    if adjust(target, pair):
      moves += 1
      if moves >= 12:
        break
      previous = None
      in_zone = False
      continue
    check()
    timed(target, False)
    return
  raise RuntimeError(target+' 입구 횃불 정렬 횟수 초과')
