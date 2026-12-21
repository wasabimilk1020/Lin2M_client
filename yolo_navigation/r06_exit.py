"""R06 exit alignment on a 1280x720 frame."""
from itertools import combinations
from math import hypot
from pathlib import Path
import time

import numpy as np

from .model_cache import load_model
from .yolo_r01_j01 import MASKS, SCAN_INTERVAL, MAX_SCAN_SECONDS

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


def traverse(target, timed, observe, approach, steer, set_key, wait, check,
             clock=time.monotonic):
  timed(target, True)
  in_zone = False
  misses = moves = map_moves = single_moves = centered = 0
  previous = None
  active_key = ''

  def drive(key, cycle=None):
    nonlocal active_key
    set_key(key)
    active_key = key
    if cycle is not None:
      wait(max(0., SCAN_INTERVAL - (clock() - cycle)), key)

  try:
    for _ in range(60):
      check()
      cycle = clock()
      pair = observe(target)
      check()
      if clock() - cycle > MAX_SCAN_SECONDS:
        raise RuntimeError(target+' 횃불 YOLO 스캔 지연')

      if pair is not None and pair[2] == 0:
        previous = None
        centered = 0
        key = steer(pair) if single_moves < 6 else ''
        if key:
          single_moves += 1
          misses = 0
          in_zone = False
          drive(key, cycle)
          continue
        pair = None

      if pair is None:
        drive('')
        previous = None
        centered = 0
        misses += 1
        if misses >= 3:
          if in_zone or map_moves >= 8:
            raise RuntimeError(target+' 입구 횃불 쌍 미검출')
          in_zone = not approach(target)
          map_moves += 1
          misses = 0
        else:
          wait(SCAN_INTERVAL, '')
        continue

      misses = 0
      key = steer(pair)
      # Confirm a newly acquired gate while stopped. Allow normal screen
      # displacement during continuous movement, as in R01 gate tracking.
      jump_limit = 155 if active_key else 30
      if previous is None or hypot(pair[0]-previous[0], pair[1]-previous[1]) > jump_limit:
        previous = pair
        centered = int(not key)
        drive('', cycle)
        continue
      previous = pair

      if key:
        centered = 0
        if moves >= 40:
          break
        moves += 1
        in_zone = False
        drive(key, cycle)
      else:
        drive('')
        centered += 1
        if centered >= 2:
          break
        wait(SCAN_INTERVAL, '')
    else:
      raise RuntimeError(target+' 입구 횃불 정렬 횟수 초과')

    if centered < 2:
      raise RuntimeError(target+' 입구 횃불 정렬 횟수 초과')
  finally:
    set_key('')

  check()
  timed(target, False)
