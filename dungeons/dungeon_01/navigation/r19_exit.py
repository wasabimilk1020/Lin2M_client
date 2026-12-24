"""R19 to C25. Coordinates are for the 1280x720 game capture."""
from math import hypot
import time

ROCK_OFFSET = 1.0
TORCH_OFFSET = 4.0
TORCH_X_OFFSET = .35


def rock_pillar(rocks, pillars):
  # Pic_3: upper rock on the left, upper pillar on the right.
  matches = []
  for x,y in rocks:
    for u,v in pillars:
      dx = u-x
      if 420 <= x <= 1100 and 40 <= y <= 340 and 40 <= v <= 340:
        if 100 <= dx <= 400 and abs(y-v) <= .45*dx:
          span = hypot(dx,y-v)
          matches.append(((x+u)/2,(y+v)/2+ROCK_OFFSET*span,
                          span,'rock_pillar',((x,y),(u,v))))
  return matches[0] if len(matches)==1 else None


def upper_torch(rows):
  candidates = []
  for l,t,r,b,conf,cls in rows:
    x,y = (l+r)/2,(t+b)/2
    if int(cls)==2 and conf>=.4 and 400<=x<=1250 and 55<=y<=300:
      if min(l,t,1280-r,720-b)>2 and b-t>=15:
        candidates.append((x,y,b-t))
  if len(candidates)!=1:
    return None
  x,y,h = candidates[0]
  # Training frames show the upper flame roughly four box heights above the gate.
  return (x+TORCH_X_OFFSET*h,y+TORCH_OFFSET*h,2*h,'upper_torch',((x,y),))


def rock_limit(span):
  return min(65,max(35,.25*span))


def rock_direction(pair, foot, right, forward):
  x,y,span = pair[:3]
  dx,dy = x-foot[0],y-foot[1]
  rx,ry = right
  fx,fy = forward
  det = rx*fy-ry*fx
  lateral = (dx*fy-dy*fx)*hypot(rx,ry)/det
  ahead = (dy*rx-dx*ry)*hypot(fx,fy)/det
  limit = rock_limit(span)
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
      rows = observe(stage)
      for l,t,r,b,conf,cls in rows:
        if conf >= .4 and 0 <= int(cls) < len(groups):
          groups[int(cls)].append(((l+r)/2,(t+b)/2))
      rocks,pillars,_ = groups
      gap = rock_pillar(rocks,pillars)
      gate = upper_torch(rows)
      point = None
      if stage=='first_rock' and any(360<x<850 and 405<y<660 for x,y in rocks):
        stage = 'rocks'
      key = 's' if stage=='first_rock' else 'sd'
      if before=='rocks' and gap:
        stage = 'rock_align'
        log({'event':'r19_passage','cue':'rock_pillar','point':gap})
      if stage=='rock_align':
        point = gap
        key = ''
        if gap:
          rock_misses = 0
          key = steer_rock(gap)
          log({'event':'r19_rock_pillar_align','point':gap,'key':key or 'CENTERED'})
          if not key:
            stage = 'torch_search'
            log({'event':'r19_passage','cue':'rock_pillar_centered','point':gap})
        else:
          rock_misses += 1
          if rock_misses>=3:
            if debug:
              debug(before,stage,None,key)
            raise RuntimeError('R21 돌무더기+돌기둥 정렬 중 미검출')
      if stage=='torch_search':
        key = 'd'
        if gate and before=='torch_search':
          stage = 'torches'
      if stage=='torches':
        point = gate
        key = ''
        if gate:
          misses = 0
          key = steer(gate[:3])
          log({'event':'r19_upper_torch_align','point':gate,'key':key or 'CENTERED'})
          centered = 0 if key else centered+1
          if centered>=2:
            if debug:
              debug(before,stage,gate,key)
            log({'event':'r19_entry','method':'upper_torch_center'})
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


def center_label(point):
  return 'UPPER TORCH TARGET' if point[3]=='upper_torch' else 'ROCK + PILLAR TARGET'


def target_limit(point):
  return max(20,.15*point[2]) if point[3]=='upper_torch' else rock_limit(point[2])


def target_polygon(point):
  x,y = point[:2]
  limit = target_limit(point)
  rx,ry = 1/hypot(1,.48),.48/hypot(1,.48)
  fx,fy = .46/hypot(.46,1),-1/hypot(.46,1)
  return [(round(x+limit*(a*rx+b*fx)),round(y+limit*(a*ry+b*fy)))
          for a,b in ((-1,-1),(1,-1),(1,1),(-1,1))]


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
    for u,v in point[4]:
      u,v = round(u),round(v)
      boxes.append({'rect':[u-9,v-9,u+9,v+9],'label':'SELECTED','color':'#43bfff'})
    boxes.append({'rect':[x-8,y-8,x+8,y+8],'label':center_label(point),'color':'#43bfff'})
    polygon = target_polygon(point)
    xs,ys = zip(*polygon)
    boxes.append({'rect':[min(xs),min(ys),max(xs),max(ys)],
                  'label':'ARRIVAL AREA','color':'#43bfff'})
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
    import numpy as np
    color = (255,190,67)
    anchors = [tuple(map(round,p)) for p in point[4]]
    for anchor in anchors:
      cv2.circle(image,anchor,10,color,2)
    if len(anchors)==2:
      cv2.line(image,*anchors,color,2)
    origin = tuple(round(sum(p[i] for p in anchors)/len(anchors)) for i in range(2))
    cv2.line(image,origin,goal,color,2)
    cv2.line(image,center,goal,(0,255,0),2)
    cv2.polylines(image,[np.array(target_polygon(point),dtype=np.int32)],True,color,2)
    cv2.circle(image,goal,8,color,2)
    label(center_label(point),
          max(0,goal[0]-110),max(17,goal[1]-12),color)
  label(f'R19 -> R21 | Stage: {stage}' + (f' (from {before})' if before!=stage else ''),
        12,24,(255,255,255))
  label(f'Active: {active_key or "STOP"} | Next: {key or "STOP"} | Objects: {len(rows)}',
        12,46,(255,255,255))
  return image

