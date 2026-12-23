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


def rock_pair(points):
  # Use the lower-left and upper-right rocks, not the rock already passed.
  pairs = [((x+u)/2,(y+v)/2,hypot(x-u,y-v))
           for x,y in points for u,v in points
           if x < 640 < u and y > v+150]
  return pairs[0] if len(pairs)==1 else None


def rock_direction(pair, foot, right, forward):
  x,y,span = pair
  dx,dy = x-foot[0],y-foot[1]
  rx,ry = right
  fx,fy = forward
  det = rx*fy-ry*fx
  lateral = (dx*fy-dy*fx)*hypot(rx,ry)/det
  ahead = (dy*rx-dx*ry)*hypot(fx,fy)/det
  limit = min(40,max(20,.05*span))
  key = 'w' if ahead > limit else 's' if ahead < -limit else ''
  return key + ('d' if lateral > limit else 'a' if lateral < -limit else '')


def traverse(observe, steer, set_key, wait, check, entry, interval, log, debug=None, *, steer_rock):
  stage = 'first_rock'
  started = changed = time.monotonic()
  misses = centered = rock_misses = 0
  try:
    while time.monotonic()-started < 16:
      check()
      cycle = time.monotonic()
      before = stage
      if cycle-changed>5 and stage!='torches':
        break
      groups = [[],[],[]]
      for l,t,r,b,conf,cls in observe(stage):
        if conf >= .4 and 0 <= int(cls) < len(groups):
          groups[int(cls)].append(((l+r)/2,(t+b)/2))
      rocks,_,flames = groups
      gap = rock_pair(rocks)
      gate = vertical_pair(flames,210,570)
      point = None
      if stage=='first_rock' and any(360<x<850 and 405<y<660 for x,y in rocks):
        stage = 'rocks'
      key = 's' if stage=='first_rock' else 'sd'
      if stage=='rocks' and gap:
        stage = 'rock_align'
        log({'event':'r19_passage','cue':'rock_pair','point':gap})
      if stage=='rock_align':
        point = gap
        key = ''
        if gap:
          rock_misses = 0
          key = steer_rock(gap)
          log({'event':'r19_rock_align','point':gap,'key':key or 'CENTERED'})
          if not key:
            stage = 'torch_search'
            log({'event':'r19_passage','cue':'rock_centered','point':gap})
        else:
          rock_misses += 1
          if rock_misses>=3:
            if debug:
              debug(before,stage,None,key)
            raise RuntimeError('R21 돌무더기 쌍 정렬 중 미검출')
      if stage=='torch_search':
        key = 'd'
        if gate:
          stage = 'torches'
      if stage=='torches':
        point = gate
        key = ''
        if gate:
          misses = 0
          key = steer(gate)
          centered = 0 if key else centered+1
          if centered>=2:
            if debug:
              debug(before,stage,gate,key)
            log({'event':'r19_entry','method':'torch_center'})
            return
        else:
          centered = 0
          misses += 1
          if misses>=3:
            set_key('')
            if debug:
              debug(before,stage,None,key)
            if entry()=='entry_arrived':
              return
            raise RuntimeError('R21 횃불 소실 후 C25 입구 밖')
      if stage!=before:
        changed = cycle
      if debug:
        debug(before,stage,point,key)
      set_key(key)
      wait(max(0.,interval-(time.monotonic()-cycle)),key)
    raise RuntimeError('R21 입구 접근 시간 초과: '+stage)
  finally:
    set_key('')


OBJECT_NAMES = ('PURPLE ROCK','STONE PILLAR','TORCH')
OBJECT_COLORS = ('#dc5adc','#ffaa1e','#ffdc3c')


def center_label(stage):
  return 'TORCH CENTER' if stage=='torches' else 'ROCK CENTER'


def overlay_boxes(rows, stage, point, foot):
  boxes = []
  for l,t,r,b,confidence,cls in rows:
    idx = int(cls)
    name = OBJECT_NAMES[idx] if 0<=idx<len(OBJECT_NAMES) else str(idx)
    color = OBJECT_COLORS[idx] if 0<=idx<len(OBJECT_COLORS) else '#ffffff'
    boxes.append({'rect':list(map(round,(l,t,r,b))),
                  'label':f'{name} {confidence:.0%}','color':color})
  x,y = map(round,foot)
  boxes.append({'rect':[x-5,y-5,x+5,y+5],'label':'PLAYER','color':'#ffffff'})
  if point is not None:
    x,y = map(round,point[:2])
    boxes.append({'rect':[x-8,y-8,x+8,y+8],'label':center_label(stage),'color':'#50e58a'})
  return boxes


def draw_debug(frame, rows, before, stage, point, active_key, key, foot):
  import cv2

  image = frame.copy()
  names = ('purple_rock','stone_pillar','torch')
  colors = ((220,90,220),(30,180,255),(60,220,255))

  def label(message, x, y, color):
    cv2.putText(image,message,(x,y),cv2.FONT_HERSHEY_SIMPLEX,.55,(0,0,0),3)
    cv2.putText(image,message,(x,y),cv2.FONT_HERSHEY_SIMPLEX,.55,color,1)

  for l,t,r,b,confidence,cls in rows:
    idx = int(cls)
    name = names[idx] if 0<=idx<len(names) else str(idx)
    color = colors[idx] if 0<=idx<len(colors) else (255,255,255)
    x1,y1,x2,y2 = map(round,(l,t,r,b))
    cv2.rectangle(image,(x1,y1),(x2,y2),color,2)
    label(f'{name} {confidence:.0%}',max(0,x1),max(17,y1-5),color)
  center = tuple(map(round,foot))
  cv2.circle(image,center,6,(255,255,255),2)
  if point is not None:
    goal = tuple(map(round,point[:2]))
    cv2.line(image,center,goal,(0,255,0),2)
    cv2.circle(image,goal,8,(0,255,0),2)
    label(center_label(stage),
          max(0,goal[0]-65),max(17,goal[1]-12),(0,255,0))
  label(f'R19 -> R21 | Stage: {stage}' + (f' (from {before})' if before!=stage else ''),
        12,24,(255,255,255))
  label(f'Active: {active_key or "STOP"} | Next: {key or "STOP"} | Objects: {len(rows)}',
        12,46,(255,255,255))
  return image
