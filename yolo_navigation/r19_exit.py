"""R19 to C25. Coordinates are for the 1280x720 game capture."""
from itertools import combinations
from math import hypot
import time


def vertical_pair(points, low, high):
  pairs = []
  for (x,y),(u,v) in combinations(points,2):
    if low <= abs(y-v) <= high and abs(x-u) < .65*abs(y-v):
      pairs.append(((x+u)/2,(y+v)/2,hypot(x-u,y-v)))
  return pairs[0] if len(pairs)==1 else None


def traverse(observe, steer, set_key, wait, check, entry, interval, log):
  stage = 'first_rock'
  started = changed = time.monotonic()
  misses = centered = 0
  try:
    while time.monotonic()-started < 16:
      check()
      cycle = time.monotonic()
      before = stage
      if cycle-changed>5 and stage!='torches':
        break
      groups = [[],[],[]]
      for l,t,r,b,conf,cls in observe(stage):
        if conf >= .4:
          groups[int(cls)].append(((l+r)/2,(t+b)/2))
      rocks,pillars,flames = groups
      pair = vertical_pair(pillars,280,620)
      gate = vertical_pair(flames,210,570)
      if stage=='first_rock' and any(360<x<850 and 405<y<660 for x,y in rocks):
        stage = 'rocks'
      gap = any(x<640<u and y>v+150 for x,y in rocks for u,v in rocks)
      if stage=='rocks' and (gap or pair):
        log({'event':'r19_passage','cue':'rock_pair' if gap else 'pillar_pair'})
        stage = 'pillars'
      if stage=='rocks' and gate and pillars:
        stage = 'pillars'
      if stage=='pillars' and gate and (pair is None or pair[0]<790):
        stage = 'torches'
      if stage!=before:
        changed = cycle
      key = 's' if stage=='first_rock' else 'sd'
      if stage=='pillars' and pair and pair[0]<730:
        key = 'd'
      if stage=='torches':
        key = ''
        if gate:
          misses = 0
          key = steer(gate)
          centered = 0 if key else centered+1
          if centered>=2:
            log({'event':'r19_entry','method':'torch_center'})
            return
        else:
          centered = 0
          misses += 1
          if misses>=3:
            set_key('')
            if entry()=='entry_arrived':
              return
            raise RuntimeError('R21 횃불 소실 후 C25 입구 밖')
      set_key(key)
      wait(max(0.,interval-(time.monotonic()-cycle)),key)
    raise RuntimeError('R21 입구 접근 시간 초과: '+stage)
  finally:
    set_key('')
