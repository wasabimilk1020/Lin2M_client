"""R06 exit alignment on a 1280x720 frame."""
from itertools import combinations
from math import hypot
from waypoint_navigation import dungeon_paths as data_paths
from ..paths import MODELS
import time

import numpy as np

from yolo_navigation.model_cache import load_model
from yolo_navigation.scan_timing import predict
from .yolo_r01_j01 import MASKS, SCAN_INTERVAL, MAX_SCAN_SECONDS

WEIGHTS = MODELS / 'r06_torch.pt'
R07_WEIGHTS = MODELS / 'r06_torch_r07.pt'
R07_ALTAR_WEIGHTS = MODELS / 'r07_altar.pt'
R07_TORCH_Y_OFFSET = 4.5
R07_TORCH_X_OFFSET = .2
R07_TORCH_SPAN = 5.0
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
    if target == 'R12':
      return [(0, MASKS['w']), (1000, MASKS['a']), (5000, 0)]
    return [(0, mask), (4000, 0)]
  events = []
  for start in range(0, duration, straight + diagonal):
    events.append((start, mask))
    if diagonal and start + straight < duration:
      events.append((start + straight, 3))
  events.append((duration, 0))
  return events


def weight_path(target=None):
  return data_paths.MODELS / (R07_WEIGHTS if target == 'R07' else WEIGHTS).name


def altar_weight_path():
  return data_paths.MODELS / R07_ALTAR_WEIGHTS.name


def detect(frame, device=0, target=None, timing=None):
  started = time.monotonic()
  model = load_model(weight_path(target), device)
  result = predict(model, timing, started=started, source=frame, imgsz=640, conf=.35, device=device, verbose=False)
  return result.boxes.data.cpu().tolist()


def upper_torch_target(rows, with_centers=False):
  # R07: upper flame stays above the player, even when the lower flame is hidden.
  candidates = []
  for l,t,r,b,conf,*_ in rows:
    x,y = (l+r)/2,(t+b)/2
    if conf>=.35 and 430<=x<=1250 and 70<=y<=350:
      if min(l,t,1280-r,720-b)>2 and b-t>=15:
        candidates.append((x,y,b-t))
  if len(candidates)!=1:
    return None
  x,y,h = candidates[0]
  goal = (x+R07_TORCH_X_OFFSET*h,y+R07_TORCH_Y_OFFSET*h,R07_TORCH_SPAN*h)
  return (*goal,((x,y),)) if with_centers else goal


def r07_torch_candidates(rows):
  candidates = []
  for l,t,r,b,conf,*_ in rows:
    x,y = (l+r)/2,(t+b)/2
    if conf>=.35 and 430<=x<=1250 and b-t>=15:
      candidates.append((x,y,b-t))
  return candidates


def detect_altar(frame, rows, target=None, device=0, timing=None):
  if target != 'R07' or len(r07_torch_candidates(rows)) != 1:
    return None
  started = time.monotonic()
  model = load_model(altar_weight_path(), device)
  result = predict(model, timing, started=started, source=frame, imgsz=640, conf=.35, device=device, verbose=False)
  return result.boxes.data.cpu().tolist()


def r07_altar_match(torch, altar_rows):
  x,y,h = torch
  matches = []
  for row in altar_rows:
    l,t,r,b,conf,*_ = row
    if conf < .35:
      continue
    # Measure the gap to the visible altar box, including clipped altars.
    gap = hypot(max(l-x,0,x-r),max(t-y,0,y-b))
    if gap <= R07_TORCH_SPAN*h and y != (t+b)/2:
      matches.append((gap,-conf,row))
  # An altar on the opposite end of the doorway must not identify the torch.
  return min(matches,key=lambda match: match[:2])[2] if matches else None


def r07_gate(rows, with_centers=False, *, altar_rows=(), info=None):
  candidates = r07_torch_candidates(rows)
  if len(candidates)==1:
    x,y,h = candidates[0]
    altar = r07_altar_match(candidates[0],altar_rows)
    if altar is None:
      if info is not None:
        info['single_torch_source'] = 'legacy'
      return upper_torch_target(rows,with_centers)
    # A flame below its altar is the upper torch; above it is the lower torch.
    direction = 1 if y > (altar[1]+altar[3])/2 else -1
    if info is not None:
      info.update(single_torch_source='altar', matched_altar=altar)
    goal = (x+direction*R07_TORCH_X_OFFSET*h,y+direction*R07_TORCH_Y_OFFSET*h,R07_TORCH_SPAN*h)
    return (*goal,((x,y),)) if with_centers else goal
  if len(candidates)!=2:
    return None
  (x,y,_),(u,v,_) = sorted(candidates,key=lambda point: point[1])
  span = hypot(u-x,v-y)
  goal = ((x+u)/2,(y+v)/2,span)
  return (*goal,((x,y),(u,v))) if with_centers else goal


def gate(target, rows, with_centers=False, *, altar_rows=(), info=None):
  if target == 'R07':
    return r07_gate(rows,with_centers,altar_rows=altar_rows,info=info)
  centers = []
  for l,t,r,b,*_ in rows:
    if min(l,t,1280-r,720-b) > 2:
      centers.append(((l+r)/2, (t+b)/2, False))

  def result(x,y,span,points):
    value = (x,y,span)
    return (*value,points) if with_centers else value

  if len(centers) == 1 and not centers[0][2]:
    x,y,_ = centers[0]
    return result(x,y,0,((x,y),))
  matches = []
  for (x,y,clipped),(u,v,other_clipped) in combinations(sorted(centers), 2):
    dx, dy = u-x, v-y
    span = hypot(dx, dy)
    if not 115 <= span <= 360:
      continue
    if (clipped and (other_clipped or y <= v)) or (other_clipped and v <= y):
      continue
    # Perspective of each doorway in the fixed north-facing camera.
    if target == 'R18' and abs(dy) > .32*dx:
      continue
    # Detections cover flames. Aim lower, at the bases of the stands.
    matches.append(result((x+u)/2, (y+v)/2 + .30*span, span, ((x,y),(u,v))))
  return matches[0] if len(matches) == 1 else None


def correction(pair, foot, right, forward):
  x,y,span = pair[:3]
  axes = np.column_stack((right,forward))
  lateral, ahead = np.linalg.solve(axes / np.linalg.norm(axes,axis=0), (x-foot[0],y-foot[1]))
  tolerance = max(20, .15*span)
  key = 'w' if ahead > tolerance else 's' if ahead < -tolerance else ''
  key += 'd' if lateral > tolerance else 'a' if lateral < -tolerance else ''
  if not key:
    return None
  return key, min(300, max(90, round(max(abs(lateral),abs(ahead))*1.5)))


def traverse(target, timed, observe, approach, steer, set_key, wait, check,
             clock=time.monotonic, log=None):
  entry_arrived = False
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
    active_key = timed(target, True) or ''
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
          drive(key, cycle)
          continue
        pair = None

      if pair is None:
        drive('')
        previous = None
        centered = 0
        misses += 1
        if misses >= 3:
          if map_moves >= 8:
            raise RuntimeError(target+(' 입구 위쪽 횃불 미검출' if target=='R07' else ' 입구 횃불 쌍 미검출'))
          outcome = approach(target)
          if outcome == 'entry_arrived':
            entry_arrived = True
            break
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
        drive(key, cycle)
      else:
        drive('')
        centered += 1
        if centered >= 2:
          break
        wait(SCAN_INTERVAL, '')
    else:
      raise RuntimeError(target+' 입구 횃불 정렬 횟수 초과')

    if centered < 2 and not entry_arrived:
      raise RuntimeError(target+' 입구 횃불 정렬 횟수 초과')
  finally:
    set_key('')

  check()
  timed(target, False)
