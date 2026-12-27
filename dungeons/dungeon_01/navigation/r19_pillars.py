"""R18 -> R19 pillar pair selection in normalized 1280x720 frames."""
from itertools import combinations
from math import hypot
import time

SCAN_START_SECONDS = 18.
INTERVAL = .2
MAX_SCANS = 40
MAX_MISSES = 3
TOLERANCE = .10
EXIT_OFFSET_Y = 100.


def choose(rows, previous=None, *, offset_y=0.):
  candidates = []
  for l,t,r,b,conf,cls in rows:
    if cls != 0 or conf < .4 or min(l,t,1280-r,720-b) <= 2:
      continue
    w,h = r-l,b-t
    if not (75 <= w <= 210 and 75 <= h <= 220):
      continue
    # The center of the pedestal footprint is above its front tip.
    candidates.append(((l+r)/2,t+.62*h,w,h))
  pairs = []
  for (x,y,w,h),(u,v,a,b) in combinations(sorted(candidates),2):
    span = u-x
    if not (405 <= span <= 690 and abs(y-v) <= .12*span):
      continue
    if not (2.8 <= 2*span/(w+a) <= 5.2 and .7 <= h/b <= 1.43):
      continue
    pair = ((x+u)/2,(y+v)/2+offset_y,span)
    if previous is not None and not consistent(previous,pair):
      continue
    pairs.append(pair)
  return pairs[0] if len(pairs)==1 else None


def consistent(a,b):
  return hypot(a[0]-b[0],a[1]-b[1]) <= 155 and abs(a[2]-b[2]) <= 110


def direction(pair, foot, right, forward):
  x,y,span = pair
  dx,dy = x-foot[0],y-foot[1]
  rx,ry = right
  fx,fy = forward
  det = rx*fy-ry*fx
  lateral = (dx*fy-dy*fx)*hypot(rx,ry)/det
  ahead = (dy*rx-dx*ry)*hypot(fx,fy)/det
  limit = span*TOLERANCE
  key = 'w' if ahead>limit else 's' if ahead < -limit else ''
  return key + ('d' if lateral>limit else 'a' if lateral < -limit else '')


def align(observe, previous, steer, set_key, wait_key, check, clock=time.monotonic):
  centered = misses = 0
  try:
    for _ in range(MAX_SCANS):
      check()
      cycle = clock()
      pair = observe(previous)
      check()
      if clock()-cycle > .9:
        raise RuntimeError('R19 돌기둥 YOLO 스캔 지연')
      if pair is None:
        set_key('')
        centered = 0
        misses += 1
        if misses >= MAX_MISSES:
          return False
        wait_key(INTERVAL,'')
        continue
      misses = 0
      # A fresh acquisition after replay completion also needs two frames.
      if previous is None:
        previous = pair
        wait_key(INTERVAL,'')
        continue
      previous = pair
      key = steer(pair)
      set_key(key)
      centered = 0 if key else centered+1
      if centered >= 2:
        return True
      wait_key(max(0.,INTERVAL-(clock()-cycle)) if key else INTERVAL,key)
    return False
  finally:
    set_key('')
