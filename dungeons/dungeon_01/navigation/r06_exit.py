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
PARTIAL_MAX_SCANS = 3
PARTIAL_MAX_SECONDS = .8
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


def detect(frame, device=0, target=None, timing=None):
  started = time.monotonic()
  model = load_model(weight_path(target), device)
  result = predict(model, timing, started=started, source=frame, imgsz=640, conf=.35, device=device, verbose=False)
  return result.boxes.data.cpu().tolist()


def gate(target, rows, with_centers=False):
  centers = []
  for l,t,r,b,*_ in rows:
    if min(l,t,1280-r,720-b) > 2:
      centers.append(((l+r)/2, (t+b)/2, False))
    elif target == 'R07' and min(l,t,1280-r) > 2 and b >= 718 and r-l >= 12 and b-t >= 12:
      # R07 lower flame may touch the bottom edge; only use it in a valid pair.
      centers.append(((l+r)/2, (t+b)/2, True))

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
    if target == 'R07' and dx > .48*abs(dy):
      continue
    # Detections cover flames. Aim lower, at the bases of the stands.
    matches.append(result((x+u)/2, (y+v)/2 + .30*span, span, ((x,y),(u,v))))
  return matches[0] if len(matches) == 1 else None


def estimate_gate(reference, single):
  # Infer only translation of a recently observed pair, not a new doorway.
  x,y,span,points = reference
  u,v = single[:2]
  candidates = [(hypot(u-px,v-py),px,py) for px,py in points]
  nearby = [p for p in candidates if p[0] <= min(100, .4*span)]
  if len(nearby) != 1:
    return None
  _,px,py = nearby[0]
  dx,dy = u-px,v-py
  return x+dx,y+dy,span,tuple((a+dx,b+dy) for a,b in points)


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
  in_zone = False
  entry_arrived = False
  misses = moves = map_moves = single_moves = centered = 0
  previous = None
  active_key = ''
  reference = None
  reference_at = 0.
  partial_scans = 0
  paired_once = False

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

      if target == 'R07' and pair is not None and pair[2] == 0 and paired_once:
        estimated = None
        if reference is not None and partial_scans < PARTIAL_MAX_SCANS and clock() - reference_at <= PARTIAL_MAX_SECONDS:
          estimated = estimate_gate(reference,pair)
        if estimated is not None:
          partial_scans += 1
          previous = estimated
          key = steer(estimated)
          if log:
            log({'event':'torch_partial','target':target,'gate':estimated[:3],
                 'single':pair[:2],'scans':partial_scans,'key':key or 'STOP'})
          misses = 0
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
              if log:
                log({'event':'torch_partial_aligned','target':target,'gate':estimated[:3]})
              break
            wait(SCAN_INTERVAL, '')
          continue
        # A previously acquired pair must never turn into a single-torch target.
        if log:
          log({'event':'torch_partial_rejected','target':target,'single':pair[:2],
               'scans':partial_scans})
        pair = None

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
        previous = reference = None
        centered = 0
        misses += 1
        if misses >= 3:
          if in_zone or map_moves >= 8:
            raise RuntimeError(target+' 입구 횃불 쌍 미검출')
          outcome = approach(target)
          if outcome == 'entry_arrived':
            entry_arrived = True
            break
          in_zone = not outcome
          if target == 'R07' and not in_zone:
            paired_once = False
            single_moves = 0
          map_moves += 1
          misses = 0
        else:
          wait(SCAN_INTERVAL, '')
        continue

      misses = 0
      if target == 'R07' and len(pair) == 4:
        paired_once = True
      key = steer(pair)
      # Confirm a newly acquired gate while stopped. Allow normal screen
      # displacement during continuous movement, as in R01 gate tracking.
      jump_limit = 155 if active_key else 30
      if previous is None or hypot(pair[0]-previous[0], pair[1]-previous[1]) > jump_limit:
        previous = pair
        reference = None
        centered = int(not key)
        drive('', cycle)
        continue
      previous = pair
      if target == 'R07' and len(pair) == 4:
        reference = pair
        reference_at = clock()
        partial_scans = 0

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

    if centered < 2 and not entry_arrived:
      raise RuntimeError(target+' 입구 횃불 정렬 횟수 초과')
  finally:
    set_key('')

  check()
  timed(target, False)
