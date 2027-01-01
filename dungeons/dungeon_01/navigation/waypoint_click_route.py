# -*- coding: utf-8 -*-
"""Recorded waypoint routes from R01, with SIFT click alignment at junctions."""
import argparse
from debug_cleanup import new_debug_run
from log_context import log_event
import json
import time
import traceback
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from waypoint_navigation import dungeon_paths as data_paths
from ..paths import DUNGEON_DIR, ROOT

import cv2
import numpy as np

from . import r06_exit, r19_pillars, r19_exit
from yolo_navigation.model_cache import load_model
from .pattern_scan import replay_until_seen
from yolo_navigation.pattern_scan import drive_until_seen
from .yolo_r01_j01 import choose_floor, floor_command, FLOOR_CENTER_RATIO
from yolo_navigation.scan_timing import predict, scan_times
from waypoint_navigation import c01_route as recorder
from . import junction_visual as floor
from . import junction_arrival as junction
from waypoint_navigation import waypoint_navigation as nav
from waypoint_navigation.settings import GAME_REGION
from waypoint_navigation.debug_overlay import Overlay
from waypoint_navigation.game_capture import YoloCapture, pillow_frame

from serial_comm import (
  keyboard,
  keyboard_combo,
  send_and_wait,
  close_serial,
  randClick,
  mouseWheel,
  randMove
)

BASE = ROOT / 'waypoint_navigation'
PLAYER_FOOT = (640, 415)
FORWARD_AXIS = (.46, -1.)
RIGHT_AXIS = (1., .48)
TOLERANCE = .15
MAX_VISUAL_MOVES = 12
MAX_MAP_MOVES = 8
MAX_SECONDS = 120
CLICK_WAIT_SECONDS = 3.0
CLICK_CENTER_MOVE_PX = 5.0
CLICK_WIDTH_CHANGE_RATIO = .03
MAX_MAP_STEP_MS = 500
MAP_RETRY_WAIT_SECONDS = 2.0
MAX_VISUAL_STEP_MS = 300
MAX_AT_TARGET_SCANS = 3
J01_FALLBACK_Y_MAX = 576
MIN_INLIERS = 12
FLOOR_WAYPOINTS = {'R01', 'J01', 'J02', 'J03', 'J06', 'R05', 'R06', 'R12', 'R13', 'R18', 'R02', 'R07', 'R21', 'R22'}
DEDICATED_FLOOR_WAYPOINTS = {'R06', 'R12', 'R18', 'R02', 'R07', 'R13', 'R21', 'R22'}
ROOM_ARRIVAL_RADIUS = 6
R14_ARRIVAL_RADIUS = 40
MAX_ROOM_MAP_MOVES = 20
MAX_ROOM_SECONDS = 240
# 지도상 방 외곽에 맞춘 보조 이동 범위 (left, top, right, bottom).
ROOM_MAP_BOUNDS = {
  'R02': (456, 616, 554, 700),
  'R06': (340, 350, 447, 454),
  'R07': (524, 340, 610, 438),
  'R12': (259, 326, 316, 416),
  'R13': (156, 395, 240, 475),
  'R18': (324, 268, 405, 321),
  'R21': (493, 153, 546, 254),
  'R22': (573, 164, 657, 251)
}
R06_CENTER_TOLERANCE = .10
R06_CENTER_SCANS = 2
R06_MAP_MISS_SCANS = 3
R06_MAX_VISUAL_SCANS = 40
# (YOLO scan delay, continuous W movement limit), in seconds.
NORTH_FLOOR_ROUTES = {
  ('J02', 'R05'): (6.0, 7.794),
  ('R05', 'R06'): (8.0, 11.180),
  ('J02', 'R06'): (17.0, 20.0),
}
YOLO_FLOOR_TARGETS = {'R05', 'R06', 'R21'}
R21_CORRIDOR_SECONDS = 4.5
# Approved screenshot (1282x729), normalized to the detector's 1280x720.
CLICK_AREA = np.array([
  (440,86),(855,86),(855,94),(1180,94),(1180,245),(880,245),
  (880,333),(906,333),(906,423),(975,423),(975,549),
  (1106,549),(1106,423),(1250,423),(1250,595),(245,595),
  (245,605),(85,605),(85,225),(242,225),(242,170),(440,170)
], dtype=np.float64)
CLICK_AREA = np.rint(CLICK_AREA * (1280/1282,720/729)).astype(np.int32)


def click_allowed(center):
  x,y = map(float,center)
  return bool(np.isfinite((x,y)).all() and cv2.pointPolygonTest(CLICK_AREA,(x,y),False)>0)


def click_area_box():
  return {'polygon':CLICK_AREA.tolist(),'color':'#50e58a'}
# The reference frames, marker centers and ellipses are in 1280x720 coordinates.
REFERENCES = (('far16', (240, 282), (230, 310), (220, 115), -13),
              ('near17', (337, 497), (337, 510), (195, 127), -14),
              ('new12', (166, 380), (164, 386), (116, 68), -13),
              ('right40', (965, 550), (965, 550), (270, 174), -5))


def scene_mask():
  mask = np.full((720, 1280), 255, np.uint8)
  for x1,y1,x2,y2 in ((0,0,1280,105),(0,105,235,212),(0,605,1280,720),
                      (0,212,75,605),(1005,125,1280,265),
                      (125,440,270,590)):
    mask[y1:y2,x1:x2] = 0
  for x,y,r in ((948,293,31),(1014,293,31),(1081,293,31),(1147,293,31),
                (1207,293,31),(949,369,34),(1040,369,34),(1130,369,34),
                (1219,369,34),(1040,473,56)):
    cv2.circle(mask,(x,y),r,0,-1)
  mask[265:325,1237:1280] = 0
  return mask


class Detector:
  def __init__(self, references=REFERENCES, ref_dir=None):
    if ref_dir is None:
      ref_dir = data_paths.REFS / 'route_floor_refs'
      if data_paths.DUNGEON_DIR.name == data_paths.DEFAULT_DUNGEON and not (ref_dir / 'far16.png').exists():
        ref_dir = BASE / 'r01_floor_refs'
    if hasattr(cv2, 'SIFT_create'):
      self.sift = cv2.SIFT_create(nfeatures=0, contrastThreshold=.012)
    else:
      self.sift = cv2.xfeatures2d.SIFT_create(nfeatures=0, contrastThreshold=.012)
    self.mask = scene_mask()
    self.matcher = cv2.BFMatcher(cv2.NORM_L2)
    self.refs = []
    for name, center, ellipse_center, axes, angle in references:
      image = cv2.imread(str(ref_dir / (name+'.png')), cv2.IMREAD_GRAYSCALE)
      mask = cv2.imread(str(ref_dir / (name+'_mask.png')), cv2.IMREAD_GRAYSCALE)
      if image is None or mask is None or image.shape != (720,1280) or mask.shape != image.shape:
        raise ValueError('참조 파일 오류: '+name)
      kp, desc = self.sift.detectAndCompute(image, mask)
      if desc is None or len(kp) < MIN_INLIERS:
        raise ValueError('참조 특징점 부족: '+name)
      theta = np.linspace(0,2*np.pi,36,endpoint=False)
      a = np.deg2rad(angle)
      rot = np.array([[np.cos(a),-np.sin(a)],[np.sin(a),np.cos(a)]])
      ring = np.column_stack((axes[0]*np.cos(theta), axes[1]*np.sin(theta))).dot(rot.T)+ellipse_center
      self.refs.append((name, center, np.float32(ring), np.float32([k.pt for k in kp]), desc))

  def detect(self, frame):
    kp, desc = self.sift.detectAndCompute(cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY),self.mask)
    if desc is None or len(kp)<2:
      return None
    results = []
    for name, center, ring, pts, ref_desc in self.refs:
      unique = {}
      for pair in self.matcher.knnMatch(ref_desc,desc,k=2):
        if len(pair)!=2:
          continue
        m,n = pair
        if m.distance < .78*n.distance:
          old = unique.get(m.trainIdx)
          if old is None or m.distance < old.distance:
            unique[m.trainIdx]=m
      matches = list(unique.values())
      if len(matches)<MIN_INLIERS:
        continue
      src = pts[[m.queryIdx for m in matches]]
      dst = np.float32([kp[m.trainIdx].pt for m in matches])
      mat, inliers = cv2.estimateAffine2D(src,dst,method=cv2.RANSAC,ransacReprojThreshold=3.5,maxIters=2500)
      if mat is None or inliers is None:
        continue
      keep = inliers.ravel().astype(bool)
      count = int(keep.sum())
      ratio = count/len(matches)
      if count<MIN_INLIERS or ratio<.35 or np.any(np.ptp(src[keep],axis=0)<(65,35)):
        continue
      sv = np.linalg.svd(mat[:,:2],compute_uv=False)
      if np.linalg.det(mat[:,:2])<=0 or sv.min()<.30 or sv.max()>2.5 or sv.max()/sv.min()>2.0:
        continue
      c = cv2.transform(np.float32([[center]]),mat)[0,0]
      r = cv2.transform(np.float32([ring]),mat)[0]
      width,height = np.ptp(r,axis=0)
      if not (100<=width<=950 and 45<=height<=600 and 0<=c[0]<=1279 and 0<=c[1]<=719):
        continue
      axes = np.column_stack((np.array(RIGHT_AXIS)/np.linalg.norm(RIGHT_AXIS),np.array(FORWARD_AXIS)/np.linalg.norm(FORWARD_AXIS)))
      lateral,forward = np.linalg.solve(axes,c-PLAYER_FOOT)/width
      lo = np.maximum(0,np.floor(r.min(axis=0))).astype(int)
      hi = np.minimum((1279,719),np.ceil(r.max(axis=0))).astype(int)
      if np.any(hi<=lo):
        continue
      results.append({'ref':name,'center':c.tolist(),'width':float(width),'counts':count,'ratio':float(ratio),
                      'lateral':float(lateral),'forward':float(forward),'points':dst[keep],
                      'boxes':[{'rect':[int(lo[0]),int(lo[1]),int(hi[0]),int(hi[1])],
                                'label':'FLOOR | {} pts'.format(count),'color':'#60cfff'}]})
    if not results:
      return None
    best = max(results,key=lambda r:r['counts'])
    # References that predict incompatible centers are not safe movement targets.
    if any(np.linalg.norm(np.array(r['center'])-best['center'])>max(30,best['width']*.20) for r in results):
      return None
    return best


def command(result):
  if 'floor_box' in result:
    key,ms,_,_ = floor_command(result['floor_box'],FLOOR_CENTER_RATIO)
    return ((key,ms),'move') if key else (None,'centered')
  lateral,forward = result['lateral'],result['forward']
  tolerance = result.get('tolerance',TOLERANCE)
  if abs(lateral)<=tolerance and abs(forward)<=tolerance:
    return None,'centered'
  key = ('w' if forward>tolerance else 's' if forward<-tolerance else '') + ('d' if lateral>tolerance else 'a' if lateral<-tolerance else '')
  ms = 180 if max(abs(lateral),abs(forward))<.30 else 300 if max(abs(lateral),abs(forward))<.8 else 450
  return (key,ms),'move'


def debug_image(frame,result,show_click_area=True):
  image = frame.copy()
  if show_click_area:
    cv2.polylines(image,[CLICK_AREA],True,(80,229,138),2)
  cv2.circle(image,PLAYER_FOOT,7,(255,255,0),2)
  if result is not None:
    x1,y1,x2,y2 = result['boxes'][0]['rect']
    center = tuple(np.rint(result['center']).astype(int))
    cv2.rectangle(image,(x1,y1),(x2,y2),(255,200,60),2)
    cv2.arrowedLine(image,PLAYER_FOOT,center,(255,200,60),2)
    cv2.drawMarker(image,center,(0,215,255),cv2.MARKER_CROSS,18,2)
    for p in result['points']:
      cv2.circle(image,tuple(np.rint(p).astype(int)),2,(0,255,0),-1)
  return image



@lru_cache(maxsize=1)
def load_candidate_detectors():
  candidate_dir = data_paths.REFS / 'route_floor_refs'
  specs = json.loads((candidate_dir/'references.json').read_text(encoding='utf-8'))
  result = {}
  for target in sorted({r['junction'] for r in specs} - {'R06', 'R21'}):
    refs = [(r['name'],r['center'],r['ellipse_center'],r['axes'],r['angle'])
            for r in specs if r['junction']==target]
    if refs:
      result[target] = Detector(refs,candidate_dir)
  return result


def detect_floor(target, frame, detector, junction_detector, candidate_detectors, landmark_rows=None, timing=None):
  if target in ('R05', 'R21'):
    from .yolo_r01_j03 import FLOOR_PATH
    net = load_model(FLOOR_PATH,0)
    prediction = predict(net,timing,source=frame,imgsz=512,conf=.25,device=0,verbose=False)
    rows = prediction.boxes.data.cpu().tolist()
    if landmark_rows is not None:
      landmark_rows.extend(rows)
    box = choose_floor(rows)
    if box is None:
      return None,'yolo_floor'
    x1,y1,x2,y2,score = box[:5]
    _,_,forward,lateral = floor_command(box,FLOOR_CENTER_RATIO)
    return {'ref':'floor_pattern','center':[(x1+x2)/2,(y1+y2)/2],
            'confidence':score,'points':[],'width':x2-x1,'floor_box':box,
            'forward':forward,'lateral':lateral,'tolerance':FLOOR_CENTER_RATIO,
            'boxes':[{'rect':list(map(round,box[:4])),'label':f'{target} FLOOR {score:.2f}',
                      'color':'#60cfff'}]},'yolo_floor'
  if target == 'R06':
    from . import route_landmarks as landmarks
    weights = landmarks.weight_path(r06=True)
    if not weights.is_file():
      raise FileNotFoundError(weights)
    rows = landmarks.boxes(frame, 1, timing=timing)
    if landmark_rows is not None:
      landmark_rows.extend(rows)
    result = landmarks.star(rows)
    if result is not None:
      axes = np.column_stack((np.array(RIGHT_AXIS)/np.linalg.norm(RIGHT_AXIS),
                              np.array(FORWARD_AXIS)/np.linalg.norm(FORWARD_AXIS)))
      offset = np.array(result['center']) - PLAYER_FOOT
      lateral, forward = np.linalg.solve(axes, offset) / result['width']
      result.update(lateral=float(lateral), forward=float(forward), tolerance=R06_CENTER_TOLERANCE)
    return result, 'yolo_star'
  if target in DEDICATED_FLOOR_WAYPOINTS:
    dedicated = candidate_detectors.get(target)
    result = dedicated.detect(frame) if dedicated is not None else None
    if target in ('R18', 'R02', 'R07', 'R13', 'R22') and result is not None and result['counts'] < 35:
      result = None
    return result, 'dedicated'
  result = detector.detect(frame) if target == 'R01' else junction_detector.detect(frame)
  source = 'existing'
  if result is None and target in candidate_detectors:
    result = candidate_detectors[target].detect(frame)
    source = 'video_candidate'

  if target == 'J02' and result is not None:
    result['tolerance'] = .30
  if target == 'J03' and result is not None:
    result['tolerance'] = .20

  return result, source


def screen_click(center, region):
  if not click_allowed(center):
    return None
  gx,gy,gw,gh = region
  x = gx+int(round(center[0]*gw/1280))
  y = gy+int(round(center[1]*gh/720))
  if not (gx<=x<gx+gw and gy<=y<gy+gh):
    return None
  if not click_allowed(((x-gx)*1280/gw,(y-gy)*720/gh)):
    return None
  return x,y


def room_map_area(grid, target, goal):
  left,top,right,bottom = ROOM_MAP_BOUNDS[target]
  yy,xx = np.ogrid[:grid.shape[0],:grid.shape[1]]
  xx = xx*nav.CELL_SIZE+nav.CELL_SIZE//2
  yy = yy*nav.CELL_SIZE+nav.CELL_SIZE//2
  area = ((grid==0) & (xx>=left) & (xx<=right) &
          (yy>=top) & (yy<=bottom)).astype(np.uint8)
  x,y = nav.nearest_open(grid,goal)
  if not area[y,x]:
    raise ValueError(target+' 문양 중심 좌표가 방 보정 영역 밖: '+str(goal))
  cv2.floodFill(area,None,(x,y),2,flags=4)
  return area==2


def map_arrival_candidate(nav, junction, grid, nodes, edge, current):
  target = edge['target']
  if target == 'R14':
    return (nav.is_open(grid,nav.to_grid(current))
            and nav.distance(current,nodes[target]['pixel']) <= R14_ARRIVAL_RADIUS)
  if nodes[target]['kind'] == 'room' and target in DEDICATED_FLOOR_WAYPOINTS:
    return nav.distance(current,nodes[target]['pixel']) <= ROOM_ARRIVAL_RADIUS
  if target == 'J01':
    x,y = current
    if not (junction.J01_WALL_X[0] <= x <= junction.J01_WALL_X[1]
            and junction.J01_WALL_Y[0] <= y <= J01_FALLBACK_Y_MAX):
      return False
    try:
      nav.nearest_open(grid,current)
    except RuntimeError:
      return False
    return True
  return junction.reached(nav,grid,edge,current,nodes)


def align_waypoint(target, observe, map_step, visual_move, click, wait, check, log,
                   region, initial_map=False, clock=time.monotonic,
                   set_visual_key=None, wait_visual_key=None):
  room = target in DEDICATED_FLOOR_WAYPOINTS
  deadline = clock()+(MAX_ROOM_SECONDS if room else MAX_SECONDS)
  max_map_moves = MAX_ROOM_MAP_MOVES if room else MAX_MAP_MOVES
  map_moves = visual_moves = at_target_scans = 0
  centered_scans = 0
  last_map_status = None
  click_attempts = verify_misses = 0
  verify_pending = False
  click_before = None

  def map_approach():
    nonlocal map_moves, at_target_scans, last_map_status
    nonlocal verify_pending, verify_misses, click_before

    if map_moves>=max_map_moves:
      raise RuntimeError(target+' 지도 보조 이동 횟수 초과')

    status = map_step(target)

    if status is True:
      map_moves += 1
      at_target_scans = 0
      last_map_status = None
      verify_pending = False
      click_before = None
      verify_misses = 0
    else:
      if status != last_map_status:
        at_target_scans = 0

      last_map_status = status
      at_target_scans += 1

      if at_target_scans>=MAX_AT_TARGET_SCANS:
        if status == 'arrival_candidate' and target not in ('R01', 'R06'):
          log({'event':'waypoint_ready','target':target,'method':'map_fallback',
               'arrival_verified':False,'map_arrival_confirmed':True,
               'map_checks':at_target_scans,'map_moves':map_moves,
               'visual_moves':visual_moves})
          return True

        raise RuntimeError(target+' 지도 목표 근처에서도 문양 미검출')

      wait(.25)

    return False

  if initial_map:
    check()
    map_approach()

  if target in YOLO_FLOOR_TARGETS:
    if set_visual_key is None or wait_visual_key is None:
      raise ValueError(target+' 연속 이동 콜백 필요')
    missed_scans = 0
    try:
      while clock()<deadline:
        check()
        cycle = clock()
        result = observe(target)
        check()
        if clock()-cycle > r06_exit.MAX_SCAN_SECONDS:
          raise RuntimeError(target+' 문양 YOLO 스캔 지연')

        if result is None:
          set_visual_key('')
          centered_scans = 0
          missed_scans += 1
          if missed_scans < R06_MAP_MISS_SCANS:
            wait(max(0.,r06_exit.SCAN_INTERVAL-(clock()-cycle)))
            continue
          missed_scans = 0
          if map_approach():
            return 'map_fallback'
          continue

        missed_scans = 0
        at_target_scans = 0
        last_map_status = None
        action,status = command(result)
        if status == 'centered':
          set_visual_key('')
          centered_scans += 1
          if centered_scans >= R06_CENTER_SCANS:
            method = 'yolo_star_center' if target == 'R06' else 'yolo_floor_center'
            log({'event':'waypoint_ready','target':target,'method':method,
                 'arrival_verified':True,'map_moves':map_moves,'visual_moves':visual_moves})
            return method
          wait(r06_exit.SCAN_INTERVAL)
          continue

        centered_scans = 0
        if visual_moves >= R06_MAX_VISUAL_SCANS:
          raise RuntimeError(target+' YOLO 문양 정렬 횟수 초과')
        key,_ = action
        set_visual_key(key)
        visual_moves += 1
        wait_visual_key(max(0.,r06_exit.SCAN_INTERVAL-(clock()-cycle)),key)
      raise RuntimeError(target+' 정렬 제한 시간 초과')
    finally:
      set_visual_key('')

  while clock()<deadline:
    check()
    result = observe(target)
    check()

    if result is None:
      centered_scans = 0
      if verify_pending and verify_misses < 2:
        verify_misses += 1
        wait(.25)
        continue

      if map_approach():
        return 'map_fallback'

      continue

    at_target_scans = 0
    last_map_status = None
    verify_misses = 0
    action,status = command(result)

    if verify_pending and status == 'centered':
      method = 'click_verified' if click_before is not None else 'visual_recovery_verified'
      log({'event':'waypoint_ready','target':target,
           'method':method,'arrival_verified':True,
           'click_attempts':click_attempts,
           'map_moves':map_moves,'visual_moves':visual_moves})
      return method

    if verify_pending and click_before is not None:
      center_before,width_before = click_before
      center_delta = float(np.linalg.norm(np.asarray(result['center'])-center_before))
      width_change = abs(result['width']-width_before)/width_before
      if center_delta<=CLICK_CENTER_MOVE_PX and width_change<=CLICK_WIDTH_CHANGE_RATIO:
        log({'event':'floor_click_no_movement','target':target,
             'click_attempts':click_attempts,'center_delta':round(center_delta,2),
             'width_change_ratio':round(width_change,4)})
        if action is None or visual_moves>=MAX_VISUAL_MOVES:
          raise RuntimeError(target+' 클릭 후 문양 보조 이동 실패')

        key,ms = action
        visual_move(target,key,min(ms,MAX_VISUAL_STEP_MS))
        visual_moves += 1
        click_before = None
        continue

    verify_pending = False
    click_before = None

    if click_attempts >= 3:
      raise RuntimeError(target+' 중앙 클릭 후 도착 확인 실패')

    xy = screen_click(result['center'],region)

    if xy is not None:
      check()
      log({'event':'floor_click','target':target,
           'center':result['center'],'screen_click':list(xy)})

      click_before = (np.asarray(result['center'],dtype=float).copy(),float(result['width']))
      click(*xy)
      click_attempts += 1

      log({'event':'floor_click_ack','target':target,
           'wait_seconds':CLICK_WAIT_SECONDS})

      wait(CLICK_WAIT_SECONDS)
      verify_pending = True
      continue

    approach = dict(result)
    approach['tolerance'] = min(result.get('tolerance', TOLERANCE), TOLERANCE)
    action, _ = command(approach)

    if action is None or visual_moves>=MAX_VISUAL_MOVES:
      raise RuntimeError(target+' 클릭 가능 영역 접근 실패')

    key,ms = action
    visual_move(target,key,min(ms,MAX_VISUAL_STEP_MS))
    visual_moves += 1

  raise RuntimeError(target+' 정렬 제한 시간 초과')


def load_recordings(nodes, recorder, directory=None):
  if directory is None:
    directory = data_paths.RECORDINGS
  recordings = {}
  for path in sorted(directory.glob('*_route.json')):
    if path.name in ('j02_r05_route.json','r05_r06_route.json'):
      continue
    route = json.loads(path.read_text(encoding='utf-8'))
    segment = route.get('segment', '')
    parts = segment.split('_') if isinstance(segment,str) else []
    if len(parts)!=2 or path.name!=segment.lower()+'_route.json':
      raise ValueError('녹화 구간과 파일명 불일치: '+path.name)
    source,target = parts
    if (source,target) in (('J02','R05'),('R05','R06')):
      continue
    if source not in nodes or target not in nodes[source]['segments']:
      raise ValueError('지도에 없는 정방향 녹화: '+path.name)
    if any(route.get(k) is False for k in ('j01_confirmed','j02_confirmed')):
      raise ValueError('미확정 기존 녹화: '+path.name)
    events,duration = recorder.validate_route(route)
    recordings[(source,target)] = (path,events,duration)
  # Keyboard routes remain available without the former replay files.
  for source,target in (('J02','R05'),('R05','R06')):
    _,seconds = NORTH_FLOOR_ROUTES[(source,target)]
    if source in nodes and target in nodes[source]['segments']:
      recordings[(source,target)] = (Path(f'{source}_{target}_keyboard'),[],round(seconds*1000))
  return recordings


def recorded_paths(recordings):
  paths = {'R01': ['R01']}
  queue = ['R01']
  for source in queue:
    for a,b in sorted(recordings):
      if a==source and b not in paths:
        paths[b] = paths[source]+[b]
        queue.append(b)
  return paths


def select_route(recordings, goal=None):
  paths = recorded_paths(recordings)
  choices = sorted(n for n in paths if n!='R01')
  if not choices:
    raise RuntimeError('R01에서 시작할 수 있는 녹화 경로 없음')
  if goal is None:
    print('이동 가능 목적지: '+', '.join(choices))
    goal = input('도착 웨이포인트: ').strip().upper()
  else:
    goal = goal.strip().upper()
  if goal not in choices:
    raise ValueError('녹화 경로가 연결되지 않은 목적지: '+goal)
  path = paths[goal]
  routes = []
  files = []
  for source,target in zip(path,path[1:]):
    file,events,duration = recordings[(source,target)]
    routes.append((source,target,events,duration))
    files.append(file.name)
  return path,routes,files


def align_room(target, map_step, wait, check, log, clock=time.monotonic):
  # Room patterns are not used. Existing arrival area is the only test here.
  deadline = clock()+MAX_SECONDS
  moves = confirmations = misses = 0
  while clock()<deadline:
    check()
    status = map_step(target)
    if status == 'arrival_candidate':
      confirmations += 1
      misses = 0
      if confirmations>=2:
        log({'event':'waypoint_ready','target':target,'method':'room_map',
             'map_arrival_confirmed':True,'map_checks':confirmations,'map_moves':moves})
        return 'room_map'
      wait(.25)
    elif status is True:
      confirmations = misses = 0
      moves += 1
      if moves>=MAX_MAP_MOVES:
        raise RuntimeError(target+' 방 지도 보조 이동 횟수 초과')
    else:
      confirmations = 0
      misses += 1
      if misses>=MAX_AT_TARGET_SCANS:
        raise RuntimeError(target+' 방 도착 영역 미확인')
      wait(.25)
  raise RuntimeError(target+' 방 도착 제한 시간 초과')


def alignment_mode(target, kind, goal=None):
  if target in FLOOR_WAYPOINTS:
    return 'floor'
  if kind == 'room':
    return 'room_map'
  return 'replay_only'


def yolo_prefix_length(routes):
  prefix = (('R01','J01'), ('J01','J02'), ('J02','J03'))
  count = 0
  for route, segment in zip(routes,prefix):
    if tuple(route[:2]) != segment:
      break
    count += 1
  return count


def north_direct_routes(routes):
  result = []
  i = 0
  while i < len(routes):
    route = routes[i]
    if tuple(route[:2]) == ('J02','R05') and i+1 < len(routes) and tuple(routes[i+1][:2]) == ('R05','R06'):
      result.append(('J02','R06',[],round(NORTH_FLOOR_ROUTES[('J02','R06')][1]*1000)))
      i += 2
    else:
      result.append(route)
      i += 1
  return result


def run_sequence(routes, align, replay, start_aligned=False):
  if not start_aligned:
    align('R01',False)
  for source,target,events,duration in routes:
    replay(source,target,events,duration)
    align(target,False)


@lru_cache(maxsize=1)
def load_live_data():
  calibration = data_paths.MAPS / 'r01_floor_position.json'
  if not calibration.exists():
    raise RuntimeError('r01_floor_position.json 없음: 기존 3번으로 R01 문양 중앙 좌표 저장')
  r01 = junction.point(json.loads(calibration.read_text(encoding='utf-8'))['position'])
  full_map,_,grid,clearance,nodes,_ = nav.load_cached_data()
  recordings = load_recordings(nodes,recorder)
  return r01,full_map,grid,clearance,nodes,recordings


@lru_cache(maxsize=1)
def load_live_detectors():
  detector = Detector()
  junction_detector = floor.FloorDetector(detector.sift,PLAYER_FOOT,FORWARD_AXIS)
  return detector,junction_detector


def select_dungeon(dungeon_id):
  from . import route_landmarks

  if data_paths.select_dungeon(dungeon_id):
    nav.load_cached_data.cache_clear()
    load_live_data.cache_clear()
    load_live_detectors.cache_clear()
    load_candidate_detectors.cache_clear()
    route_landmarks.model.cache_clear()


def initialize_navigation(device=0, dungeon_id=data_paths.DEFAULT_DUNGEON):
  from .yolo_r01_j03 import preload_models

  if dungeon_id != DUNGEON_DIR.name:
    raise ValueError(f'지원하지 않는 던전: {dungeon_id}')
  select_dungeon(dungeon_id)
  preload_models(device)
  r06_exit.load_model(r06_exit.weight_path(), device)
  r06_exit.load_model(r06_exit.weight_path('R07'), device)
  r06_exit.load_model(r06_exit.altar_weight_path(), device)
  load_live_data()
  load_live_detectors()
  load_candidate_detectors()


def live(show_overlay=True, use_candidates=True, goal=None, dungeon_id=data_paths.DEFAULT_DUNGEON, hwnd=None):
  if dungeon_id != DUNGEON_DIR.name:
    raise ValueError(f'지원하지 않는 던전: {dungeon_id}')
  select_dungeon(dungeon_id)
  cv2.setNumThreads(3)
  r01,full_map,grid,clearance,nodes,recordings = load_live_data()
  route_path,routes,route_files = select_route(recordings,goal)
  yolo_count = yolo_prefix_length(routes)
  yolo_target = routes[yolo_count-1][1] if yolo_count else None
  replay_routes = north_direct_routes(routes[yolo_count:])
  route_label = ' -> '.join(route_path)
  print('선택 경로: '+route_label)
  nav.position.MAP_REGION = nav.MAP_REGION
  room = nodes['R01']['start_cells']
  area = np.zeros_like(grid,dtype=bool)
  for x,y in room:
    area[y,x] = True
  map_targets = {'R01':r01}
  map_areas = {'R01':area}
  incoming_edges = {}
  for source,target,_,_ in routes:
    edge = nodes[source]['segments'][target]
    incoming_edges[target] = edge
    map_targets[target] = junction.point(nodes[target]['pixel'])
    if target in DEDICATED_FLOOR_WAYPOINTS:
      allowed = room_map_area(grid,target,map_targets[target])
    else:
      allowed = nav.path_area(grid,edge['path'],5)
      if nodes[target]['kind']=='room':
        for x,y in nav.exit_acceptance(edge,None):
          allowed[y,x] = True
    if target == 'R14':
      for y,x in np.argwhere(grid == 0):
        if nav.distance(nav.to_pixel((x,y)),nodes[target]['pixel']) <= R14_ARRIVAL_RADIUS+3:
          allowed[y,x] = True
    map_areas[target] = allowed
  if 'R06' in incoming_edges and 'R05' in map_areas:
    # A failed direct run can end anywhere along the two valid corridors.
    map_areas['R06'] |= map_areas['R05'] | nav.path_area(grid,incoming_edges['R06']['path'],5)
  for target,point in map_targets.items():
    x,y = nav.nearest_open(grid,point)
    if not map_areas[target][y,x]:
      raise ValueError('{} 저장 좌표가 해당 이동 구역 밖: {}'.format(target,point))
  if GAME_REGION[2]<=0 or GAME_REGION[3]<=0 or abs(GAME_REGION[2]/GAME_REGION[3]-16/9)>.06:
    raise ValueError('settings.py의 GAME_REGION 확인')
  detector = junction_detector = None
  candidate_detectors = {}
  if not yolo_count or any(tuple(route[:2]) not in NORTH_FLOOR_ROUTES for route in replay_routes):
    detector,junction_detector = load_live_detectors()
    candidate_detectors = load_candidate_detectors() if use_candidates else {}
  debug_run = new_debug_run()
  log_event('navigation', 'DEBUG_CREATED', dungeon_id=dungeon_id, goal=route_path[-1],
            route=route_path, path=str(debug_run), result_file=str(debug_run/'result.jsonl'))
  run_dir = debug_run
  overlay = Overlay(GAME_REGION,enabled=show_overlay and not yolo_count)
  capture_session = YoloCapture(GAME_REGION, hwnd=hwnd)
  keys = None
  serial_used = False
  seq = 0
  last_map_position = None
  since_map_ms = 0

  def log(info):
    info = dict(info,time=datetime.now().isoformat(timespec='milliseconds'))
    info.update(dungeon_id=dungeon_id, debug_segment=run_dir.name if run_dir!=debug_run else None)
    print(info)
    with (debug_run/'result.jsonl').open('a',encoding='utf-8') as f:
      f.write(json.dumps(info,ensure_ascii=False)+'\n')
    if info.get('event') == 'capture_backend':
      log_event('navigation', 'CAPTURE_BACKEND', info.get('backend'), dungeon_id=dungeon_id,
                reason=info.get('reason'), attempt_count=info.get('attempt_count'),
                startup_ms=info.get('startup_ms'), result_file=str(debug_run/'result.jsonl'))
    if info.get('event') == 'waypoint_ready':
      log_event('navigation', 'WAYPOINT_READY', dungeon_id=dungeon_id, target=info.get('target'),
                method=info.get('method'), arrival_verified=info.get('arrival_verified'))
    if info.get('result') in ('stopped','route_complete'):
      log_event('navigation', 'ROUTE_END', info['result'], dungeon_id=dungeon_id,
                goal=route_path[-1], error=info.get('error'), note=info.get('note'),
                result_file=str(debug_run/'result.jsonl'))


  def wait(seconds):
    deadline = time.monotonic()+seconds
    while True:
      keys.check()
      remaining = deadline-time.monotonic()
      if remaining<=0:
        return
      time.sleep(min(.05,remaining))

  def capture_frame(yolo=True):
    keys.check()
    return capture_session.grab(overlay) if yolo else pillow_frame(GAME_REGION, overlay)

  def observe(target, during_keyboard=False):
    nonlocal seq
    started = time.monotonic()
    frame = capture_frame(yolo=target in YOLO_FLOOR_TARGETS)
    captured = time.monotonic()
    landmark_rows = []
    timing = {}
    result, source = detect_floor(target, frame, detector, junction_detector, candidate_detectors, landmark_rows, timing)
    keys.check()
    seq += 1
    boxes = [] if target in YOLO_FLOOR_TARGETS else [click_area_box()]
    finished = time.monotonic()
    info = {'event':'keyboard_floor_scan' if during_keyboard else 'floor_scan',
            'target':target,'frame':seq,'match':result is not None,
            'processing_ms':round((finished-started)*1000)}
    rejected_boxes = []
    if source in ('yolo_star','yolo_floor'):
      info.update(reference_source=source, landmark_detections=landmark_rows,
                  **scan_times(started, captured, finished, timing))
    if result is not None:
      info.update({k:v for k,v in result.items() if k not in ('points','boxes')})
      x,y = map(int,np.rint(result['center']))
      info.update(reference_source=source,status=command(result)[1],
                  click_allowed=target not in YOLO_FLOOR_TARGETS and screen_click(result['center'],GAME_REGION) is not None)
      boxes += result['boxes']+[{'rect':[x-5,y-5,x+5,y+5],
                                'label':'CENTER ({},{})'.format(x,y),'color':'#ffcf48'}]
      detail = target+' | '+info['status'].upper()
      if source in ('yolo_star','yolo_floor'):
        overlay.show('YOLO FLOOR',f'{detail} | WASD | {info["total_ms"]:.0f}ms',boxes)
      else:
        overlay.show('SIFT FLOOR',detail+(' | CLICK OK' if info['click_allowed'] else ' | CLICK BLOCKED'),boxes)
    elif source in ('yolo_star','yolo_floor'):
      rejected_boxes = [{'rect':list(map(round,b[:4])), 'label':f"{target} {'HUB' if target == 'R06' else 'FLOOR'} {b[4]:.2f}",
                         'color':'#ff9f43'} for b in landmark_rows]
      status = 'REJECTED' if landmark_rows else 'NOT FOUND'
      info['status'] = status.lower()
      overlay.show('YOLO FLOOR', f'{target} | {status} | {info["total_ms"]:.0f}ms',
                   boxes + rejected_boxes)
    else:
      overlay.show('SCAN',target+' floor not found',boxes)
    log(info)
    if during_keyboard and result is None and seq % 5 != 1:
      return result
    cv2.imwrite(str(run_dir/('%03d_raw.png'%seq)),frame)
    marked = debug_image(frame,result,show_click_area=target not in YOLO_FLOOR_TARGETS)
    for b in rejected_boxes:
      x1,y1,x2,y2 = b['rect']
      cv2.rectangle(marked,(x1,y1),(x2,y2),(67,159,255),2)
      cv2.putText(marked,b['label'],(x1,max(15,y1-5)),cv2.FONT_HERSHEY_SIMPLEX,
                  .5,(67,159,255),1,cv2.LINE_AA)
    cv2.imwrite(str(run_dir/('%03d_match.jpg'%seq)),marked)
    return result

  def move(target,key,ms,visual):
    nonlocal serial_used, since_map_ms
    keys.check()
    serial_used = True
    overlay.show('VISUAL APPROACH' if visual else 'MAP APPROACH',
                 '{} | {} {}ms'.format(target,key.upper(),ms),[click_area_box()])
    log({'event':'floor_move' if visual else 'map_move','target':target,'key':key,'ms':ms})
    if len(key)>1:
      keyboard_combo(key,ms)
    else:
      keyboard(key,ms)
    since_map_ms += ms
    wait(.22 if visual else nav.MOVE_SETTLE)

  def map_step(target, exit_target=None):
    nonlocal serial_used, last_map_position, since_map_ms
    keys.check()
    serial_used = True
    if (target,exit_target)==('R19','R21'):
      allowed = nav.path_area(grid,nodes[target]['segments'][exit_target]['path'],5)
    else:
      goal = map_targets[target]
      allowed = map_areas[target]
    entry = nodes[target]['segments'][exit_target]['entry'] if exit_target else ()
    if target=='R06' and exit_target:
      allowed = allowed.copy()
      for x,y in entry:
        allowed[y,x] = True
    overlay.show('MAP CHECK',target,[click_area_box()])

    def capture(fm, filename):
      keys.check()
      with overlay.hidden():
        pos = nav.position.capture_position(fm,str(run_dir/('map_%d_%s'%(time.time_ns(),filename))))
      keys.check()
      return pos

    def entry_candidate(pos):
      cell = nav.to_grid(pos)
      if cell in entry:
        return True
      # R07 map matching may land just inside a wall cell near the doorway.
      # Accept only a small snap to the nearest open entry cell.
      if (target,exit_target)==('R06','R07') and not nav.is_open(grid,cell):
        snapped = nav.nearest_open(grid,pos)
        return snapped in entry and nav.distance(nav.to_pixel(snapped),pos)<=4
      return False

    def validate(pos):
      if entry_candidate(pos):
        return
      x,y = nav.nearest_open(grid,pos)
      if not allowed[y,x]:
        if target in DEDICATED_FLOOR_WAYPOINTS:
          raise ValueError(target+' 지도상 방 보정 영역에서 벗어남: '+str(pos))
        raise ValueError(target+' 지도상 기존 통로/시작 방에서 벗어남: '+str(pos))

    def on_failure(attempt, exc, retry):
      log({'event':'map_position_rejected','target':target,'attempt':attempt,
           'previous':last_map_position,'movement_ms':since_map_ms,'error':str(exc),'retry':retry})
      if retry:
        wait(MAP_RETRY_WAIT_SECONDS)

    current = nav.capture_verified(full_map,grid,capture,last_map_position,since_map_ms,validate,on_failure)
    last_map_position = current
    since_map_ms = 0
    keys.check()
    start_cell = nav.nearest_open(grid,current)
    if exit_target:
      if entry_candidate(current):
        log({'event':'torch_entry_arrival','target':exit_target,'position':current,
             'segment':nodes[target]['segments'][exit_target]['id'],'arrival_verified':True})
        return 'entry_arrived'
      if target=='R19':
        return 'outside'
      log({'event':'torch_map','target':exit_target,'position':current,
           'entry_cells':sorted(entry),'arrival_verified':False})
      if start_cell in entry:
        # A position snapped from a wall cell is not necessarily an arrival.
        key,ms,_,_ = nav.local_command(grid,clearance,current,entry,allowed,{},set())
      else:
        path = nav.grid_search(grid,clearance,start_cell,entry,allowed)
        if not path or len(path)<2:
          raise RuntimeError(exit_target+' 횃불 입구 보조 경로 없음')
        key,ms,_ = nav.next_command(path,current,nav.INITIAL_SPEED)
      move(exit_target,key,min(MAX_MAP_STEP_MS,ms),False)
      return True
    goal_cell = nav.nearest_open(grid,goal)
    log({'event':'map_position','target':target,'position':current,'goal':goal})
    if target in incoming_edges and map_arrival_candidate(nav,junction,grid,nodes,incoming_edges[target],current):
      log({'event':'map_arrival_candidate','target':target,'position':current,'arrival_verified':False})
      return 'arrival_candidate'
    if start_cell==goal_cell:
      log({'event':'map_target_cell','target':target,'position':current,'arrival_verified':False})
      return False
    path = nav.grid_search(grid,clearance,start_cell,{goal_cell},allowed)
    if not path or len(path)<2:
      raise RuntimeError(target+' 지도 보조 경로 없음')
    key,ms,_ = nav.next_command(path,current,nav.INITIAL_SPEED)
    max_step = 800 if target == 'R01' else MAX_MAP_STEP_MS
    move(target,key,min(max_step,ms),False)
    return True

  def click(x,y):
    nonlocal serial_used, last_map_position, since_map_ms
    keys.check()
    serial_used = True
    overlay.show('FLOOR CLICK','({},{}) | wait {}s'.format(x,y,CLICK_WAIT_SECONDS),overlay.state['boxes'])
    success,message = randClick(x,y,0,0,0)
    if not success:
      raise RuntimeError('클릭 명령 실패: '+str(message))
    last_map_position = None
    since_map_ms = 0

  def send_state(mask):
    nonlocal serial_used
    serial_used = True
    send_and_wait('16!{}'.format(mask),timeout=.75)

  def timed_exit(target, initial):
    nonlocal since_map_ms
    events = r06_exit.events_for(target, initial)
    duration = events[-1][0]
    stage = 'initial' if initial else 'corridor'
    overlay.show('R06 '+stage.upper(), f'{target} | {duration}ms', [])
    log({'event':'torch_'+stage,'target':target,'duration_ms':duration})
    keys.check()
    if initial and target in r06_exit.ROUTES:
      # Preserve the last movement key at the initial-pattern deadline.
      held_mask = events[-2][1]
      held_key = recorder.key_names(held_mask)
      events[-1] = (duration,held_mask)
      with recorder.timer_resolution():
        recorder.replay_events(events,duration,
                               lambda mask: set_exit_key(recorder.key_names(mask) if mask else ''),
                               keys.check)
      set_exit_key(held_key)
      log({'event':'torch_handoff','target':target,'active_key':held_key})
      return held_key
    with recorder.timer_resolution():
      try:
        recorder.replay_events(events,duration,send_state,keys.check)
      finally:
        send_state(0)
    since_map_ms += duration
    wait(nav.MOVE_SETTLE)

  exit_mask = 0
  exit_last_send = exit_accounted_at = 0.

  def set_exit_key(key, floor_target=None, *, event=None):
    nonlocal exit_mask, exit_last_send, exit_accounted_at, since_map_ms
    value = r06_exit.MASKS[key]
    now = time.monotonic()
    if exit_mask:
      since_map_ms += round((now-exit_accounted_at)*1000)
    if value != exit_mask or (value and now-exit_last_send >= recorder.HEARTBEAT_SECONDS):
      send_state(value)
      sent = time.monotonic()
      if exit_mask:
        since_map_ms += round((sent-now)*1000)
      if value != exit_mask:
        info = {'event':'torch_key','key':key or 'STOP','mask':value}
        if floor_target is not None:
          info.update(event='floor_key',target=floor_target)
        if event is not None:
          info['event'] = event
        log(info)
      exit_mask, exit_last_send = value, sent
      now = sent
    exit_accounted_at = now

  def wait_exit(seconds,key,floor_target=None, *, event=None):
    deadline = time.monotonic()+seconds
    while time.monotonic() < deadline:
      keys.check()
      set_exit_key(key,floor_target,event=event)
      time.sleep(min(.03,max(0.,deadline-time.monotonic())))

  def observe_exit(target):
    nonlocal seq
    started = time.monotonic()
    frame = capture_frame()
    captured = time.monotonic()
    timing = {}
    rows = r06_exit.detect(frame,target=target,timing=timing)
    keys.check()
    altar_rows = r06_exit.detect_altar(frame,rows,target=target,timing=timing) if target=='R07' else None
    if altar_rows is not None:
      keys.check()
    info = {}
    pair = r06_exit.gate(target,rows,with_centers=target == 'R07',
                         altar_rows=altar_rows or (),info=info)
    times = scan_times(started, captured, time.monotonic(), timing)
    boxes = [{'rect':list(map(round,b[:4])), 'label':f'TORCH {b[4]:.2f}',
              'color':'#ff9f43'} for b in rows]
    for b in altar_rows or ():
      selected = b == info.get('matched_altar')
      boxes.append({'rect':list(map(round,b[:4])),
                    'label':f'{"SELECTED " if selected else ""}ALTAR {b[4]:.2f}',
                    'color':'#c67aff'})
    alignment = 'none'
    if pair:
      x,y = map(round,pair[:2])
      label = 'SINGLE TORCH' if pair[2] == 0 else 'GATE'
      if target=='R07':
        alignment = ('torch_pair' if len(pair[3])==2 else
                     'upper_torch' if pair[1] > pair[3][0][1] else 'lower_torch')
        label = {'torch_pair':'TORCH PAIR TARGET','upper_torch':'UPPER TORCH TARGET',
                 'lower_torch':'LOWER TORCH TARGET'}[alignment]
        for i,point in enumerate(pair[3]):
          u,v = map(round,point)
          boxes.append({'rect':[u-9,v-9,u+9,v+9],
                        'label':'SELECTED UPPER TORCH' if i==0 and alignment!='lower_torch' else 'SELECTED LOWER TORCH',
                        'color':'#43bfff'})
        limit = max(20,.15*pair[2])
        right = np.array(RIGHT_AXIS)/np.linalg.norm(RIGHT_AXIS)
        forward = np.array(FORWARD_AXIS)/np.linalg.norm(FORWARD_AXIS)
        area = [np.array(pair[:2])+limit*(a*right+b*forward)
                for a,b in ((-1,-1),(1,-1),(1,1),(-1,1))]
        xs,ys = zip(*area)
        boxes.append({'rect':[round(min(xs)),round(min(ys)),round(max(xs)),round(max(ys))],
                      'label':'ARRIVAL AREA', 'color':'#43bfff'})
      boxes.append({'rect':[x-6,y-6,x+6,y+6], 'label':label, 'color':'#50e58a'})
    active_key = recorder.key_names(exit_mask)
    overlay.show('YOLO TORCH', f'{target} | {active_key.upper() or "STOP"} | {times["total_ms"]:.0f}ms', boxes)
    seq += 1
    log({'event':'torch_scan','target':target,'seq':seq,'detections':rows,
         'gate':pair[:3] if pair else None,'active_key':active_key,
         'torch_centers':pair[3] if pair and len(pair) == 4 else None,
         **({'alignment':alignment,'altar_detections':altar_rows,**info} if target=='R07' else {}),
         **({'offset_y_ratio':r06_exit.R07_TORCH_Y_OFFSET * (1 if alignment=='upper_torch' else -1)}
            if alignment in ('upper_torch','lower_torch') else {}), **times})
    if (target=='R07' and pair) or seq % 5 == 1 or not exit_mask:
      cv2.imwrite(str(run_dir/f'{seq:03d}_raw.png'),frame)
      for box in boxes:
        l,t,r,b = box['rect']
        color = (138,229,80) if box['label'] in ('GATE','SINGLE TORCH','UPPER TORCH TARGET','LOWER TORCH TARGET','TORCH PAIR TARGET') else (255,191,67) if box['color']=='#43bfff' else (255,122,198) if box['color']=='#c67aff' else (67,159,255)
        if target=='R07' and box['label']=='ARRIVAL AREA':
          cv2.polylines(frame,[np.rint(area).astype(np.int32)],True,color,2)
        else:
          cv2.rectangle(frame,(l,t),(r,b),color,2)
        cv2.putText(frame,box['label'],(l,max(15,t-5)),cv2.FONT_HERSHEY_SIMPLEX,.5,color,1)
      if target=='R07' and pair:
        for point in pair[3]:
          cv2.line(frame,tuple(map(round,point)),(x,y),(255,191,67),2)
        cv2.circle(frame,PLAYER_FOOT,6,(255,255,255),2)
        cv2.line(frame,PLAYER_FOOT,(x,y),(138,229,80),2)
      cv2.imwrite(str(run_dir/f'{seq:03d}_match.jpg'),frame)
    return pair

  def steer_exit(pair):
    cmd = r06_exit.correction(pair,PLAYER_FOOT,RIGHT_AXIS,FORWARD_AXIS)
    return cmd[0] if cmd else ''

  pillar_model = pillar_pair = None
  r19_exit_offset = (r19_pillars.EXIT_OFFSET_Y
                     if dungeon_id == data_paths.DEFAULT_DUNGEON
                     and any(tuple(route[:2]) == ('R19','R21') for route in replay_routes)
                     and (data_paths.MODELS/'r19_exit.pt').is_file() else 0.)
  r19_departure_aligned = False

  def observe_pillars(previous=None):
    nonlocal seq
    started = time.monotonic()
    frame = capture_frame()
    captured = time.monotonic()
    timing = {}
    result = predict(pillar_model,timing,source=frame,imgsz=640,conf=.4,device=0,verbose=False)
    rows = result.boxes.data.cpu().tolist()
    pair = r19_pillars.choose(rows,previous,offset_y=r19_exit_offset)
    seq += 1
    times = scan_times(started,captured,time.monotonic(),timing)
    log({'event':'r19_scan','target':'R19','seq':seq,'detections':rows,'pair':pair,
         'offset_y':r19_exit_offset,'active_key':recorder.key_names(exit_mask), **times})
    boxes = [{'rect':list(map(round,b[:4])), 'label':f'STONE PILLAR {b[4]:.0%}',
              'color':'#ffaa1e'} for b in rows]
    if pair:
      x,y = map(round,pair[:2])
      boxes.append({'rect':[x-8,y-8,x+8,y+8], 'label':'PILLAR TARGET' if r19_exit_offset else 'PILLAR CENTER', 'color':'#50e58a'})
    overlay.show('YOLO R19 PILLARS', f'{recorder.key_names(exit_mask).upper() or "STOP"} | {times["total_ms"]:.0f}ms', boxes)
    if seq%5 == 1 or pair is None:
      for l,t,r,b,*_ in rows:
        cv2.rectangle(frame,(round(l),round(t)),(round(r),round(b)),(0,180,255),2)
      if pair:
        cv2.circle(frame,tuple(map(round,pair[:2])),7,(0,255,0),2)
      cv2.imwrite(str(run_dir/f'{seq:03d}_r19.jpg'),frame)
    return pair

  def replay(source,target,events,duration):
    nonlocal last_map_position, since_map_ms, pillar_model, pillar_pair, run_dir
    run_dir = debug_run / f'{source}_{target}'.lower()
    run_dir.mkdir(exist_ok=True)
    keys.check()
    if (source,target)==('R19','R21') and dungeon_id==data_paths.DEFAULT_DUNGEON:
      weights = data_paths.MODELS/'r19_exit.pt'
      if weights.is_file():
        model = load_model(weights,0)
        from .yolo_r01_j03 import FLOOR_PATH
        load_model(FLOOR_PATH,0)
        last_map_position = None
        since_map_ms = 0

        debug_frame = None

        def observe_route(stage):
          nonlocal seq, debug_frame
          started = time.monotonic()
          frame = capture_frame()
          captured = time.monotonic()
          timing = {}
          result = predict(model,timing,source=frame,imgsz=640,conf=.4,classes=[0,1],device=0,verbose=False)
          rows = result.boxes.data.cpu().tolist()
          seq += 1
          active_key = recorder.key_names(exit_mask)
          times = scan_times(started,captured,time.monotonic(),timing)
          log({'event':'r19_exit_scan','stage':stage,'seq':seq,'detections':rows,
               'active_key':active_key, **times})
          debug_frame = (frame, rows, active_key, times['total_ms'])
          return rows

        def save_route_debug(before, stage, point, key):
          frame, rows, active_key, total_ms = debug_frame
          boxes = r19_exit.overlay_boxes(rows,stage,point,PLAYER_FOOT)
          overlay.show('R19 -> R21',
                       f'{stage} | {active_key} -> {key or "STOP"} | {total_ms:.0f}ms',boxes)
          if point is not None or seq%5==1 or not rows or before!=stage or not key:
            cv2.imwrite(str(run_dir/f'{seq:03d}_r19_exit_raw.jpg'),frame)
            annotated = r19_exit.draw_debug(frame,rows,before,stage,point,
                                            active_key,key,PLAYER_FOOT)
            cv2.imwrite(str(run_dir/f'{seq:03d}_r19_exit.jpg'),annotated)

        overlay.show('R19 -> R21','YOLO',[])
        r19_exit.traverse(observe_route,
                          lambda key: set_exit_key(key,target,event='r19_key'),
                          lambda seconds,key: wait_exit(seconds,key,target,event='r19_key'),
                          keys.check,r06_exit.SCAN_INTERVAL,log,debug=save_route_debug,
                          steer_rock=lambda pair: r19_exit.rock_direction(
                            pair,PLAYER_FOOT,RIGHT_AXIS,FORWARD_AXIS),
                          initial_s_seconds=0. if r19_departure_aligned else r19_exit.MAP_FALLBACK_S_SECONDS)
        segment = source+' -> '+target
        overlay.show('KEYBOARD',segment+' | D',[])
        log({'event':'keyboard_start','segment':segment,'key':'d',
             'scan_delay_s':R21_CORRIDOR_SECONDS,'duration_s':R21_CORRIDOR_SECONDS})
        started = time.monotonic()
        try:
          keys.check()
          set_exit_key('d',target)
          wait_exit(R21_CORRIDOR_SECONDS,'d',target)
        finally:
          set_exit_key('',target)
        log({'event':'keyboard_end','segment':segment,'reason':'floor_alignment',
             'elapsed_ms':round((time.monotonic()-started)*1000)})
        return
      log({'event':'r19_exit_replay','reason':'model_missing'})
    if source == 'R06' and target in r06_exit.ROUTES:
      last_map_position = None
      since_map_ms = 0
      r06_exit.traverse(target,timed_exit,observe_exit,lambda t: map_step('R06',t),
                        steer_exit,set_exit_key,wait_exit,keys.check,log=log)
      return
    if (source,target) in NORTH_FLOOR_ROUTES:
      if target == 'R05':
        from .yolo_r01_j03 import FLOOR_PATH
        load_model(FLOOR_PATH,0)
      else:
        from . import route_landmarks as landmarks
        landmarks.model(0,r06=True)
      scan_delay,seconds = NORTH_FLOOR_ROUTES[(source,target)]
      last_map_position = None
      since_map_ms = 0
      seen = 0

      def scan(_key):
        nonlocal seen
        result = observe(target,during_keyboard=True)
        seen = seen + 1 if result is not None else 0
        return result if seen >= R06_CENTER_SCANS else None

      segment = source+' -> '+target
      overlay.show('KEYBOARD',segment+' | W',[])
      log({'event':'keyboard_start','segment':segment,'key':'w',
           'scan_delay_s':scan_delay,'duration_s':seconds})
      started = time.monotonic()
      detected = drive_until_seen(
        seconds,lambda elapsed: ('w',max(0.,seconds-elapsed)),
        lambda key: set_exit_key(key,target),keys.check,scan,
        scan_interval=r06_exit.SCAN_INTERVAL,max_scan_seconds=r06_exit.MAX_SCAN_SECONDS,
        scan_delay=scan_delay)
      log({'event':'keyboard_end','segment':segment,'reason':'yolo_floor' if detected else 'timeout',
           'elapsed_ms':round((time.monotonic()-started)*1000)})
      return
    pillar_model = pillar_pair = None
    if (source,target) == ('R18','R19') and dungeon_id == data_paths.DEFAULT_DUNGEON:
      weights = data_paths.MODELS/'r19_pillar.pt'
      if weights.is_file():
        pillar_model = load_model(weights,0)
      else:
        log({'event':'r19_map_fallback','reason':'model_missing'})
    segment = source+' -> '+target
    overlay.show('REPLAY',segment,[click_area_box()])
    log({'event':'replay_start','segment':segment,'duration_ms':duration})
    if pillar_model is not None:
      started = time.monotonic()
      previous = None

      def scan_pillars():
        nonlocal previous, pillar_pair
        if time.monotonic()-started < r19_pillars.SCAN_START_SECONDS:
          return None
        pair = observe_pillars()
        if pair and previous and r19_pillars.consistent(previous,pair):
          pillar_pair = pair
          return pair
        previous = pair
        return None

      with recorder.timer_resolution():
        late, detected = replay_until_seen(
          lambda check: recorder.replay_events(events,duration,send_state,check),
          scan_pillars,keys.check,lambda: send_state(0))
      elapsed_ms = round((time.monotonic()-started)*1000)
      log({'event':'replay_end','segment':segment,'max_schedule_late_ms':late,
           'reason':'r19_pillars' if detected else 'complete','elapsed_ms':elapsed_ms})
      if pillar_pair is None:
        wait(nav.MOVE_SETTLE)
      return
    with recorder.timer_resolution():
      late = recorder.replay_events(events,duration,send_state,keys.check)
      send_state(0)
    wait(nav.MOVE_SETTLE)
    log({'event':'replay_end','segment':segment,'max_schedule_late_ms':late})

  def align(target,initial_map):
    nonlocal last_map_position, since_map_ms, run_dir, r19_departure_aligned
    if run_dir==debug_run:
      run_dir = debug_run / target.lower()
      run_dir.mkdir(exist_ok=True)
    last_map_position = None
    since_map_ms = 0
    log({'event':'alignment_start','target':target,'initial_map':initial_map})
    mode = alignment_mode(target,nodes[target]['kind'],route_path[-1])
    if target == 'R19':
      r19_departure_aligned = False
    if target == 'R19' and pillar_model is not None:
      centered = r19_pillars.align(
        observe_pillars,pillar_pair,
        lambda pair: r19_pillars.direction(pair,PLAYER_FOOT,RIGHT_AXIS,FORWARD_AXIS),
        lambda key: set_exit_key(key,target),
        lambda seconds,key: wait_exit(seconds,key,target),keys.check)
      if centered:
        r19_departure_aligned = bool(r19_exit_offset)
        log({'event':'waypoint_ready','target':target,'method':'yolo_r19_pillars',
             'arrival_verified':True,'offset_y':r19_exit_offset})
        return 'yolo_r19_pillars'
      log({'event':'r19_map_fallback','reason':'pair_lost_or_scan_limit'})
      wait(nav.MOVE_SETTLE)
    if mode == 'room_map':
      return align_room(target,map_step,wait,keys.check,log)
    if mode == 'replay_only':
      keys.check()
      log({'event':'waypoint_ready','target':target,'method':'replay_only',
           'arrival_verified':False,'reason':'transit_room' if target == 'R05' else 'no_confirmed_floor_marker'})
      return 'replay_only'
    result = align_waypoint(target,observe,map_step,lambda t,k,ms: move(t,k,ms,True),
                            click,wait,keys.check,log,GAME_REGION,initial_map,
                            set_visual_key=lambda k: set_exit_key(k,target),
                            wait_visual_key=lambda seconds,k: wait_exit(seconds,k,target))

    return result

  try:
    log({'event':'start','route_files':route_files,'route':route_path,
         'map_targets':map_targets,'video_candidates':use_candidates,
         'yolo_target':yolo_target,'replay_route_files':route_files[yolo_count:],
         'click_wait_seconds':CLICK_WAIT_SECONDS})
    print('R01 시작 방, 북쪽 고정, 자동 사냥/탑승 해제, 지도 닫기. 5초 내 게임 창 활성화. F12 중단.')
    if hwnd is None:
      time.sleep(5)
    keys = recorder.WindowsKeys()
    keys.check()
    send_state(0)
    log({'event':'capture_backend', **capture_session.start()})
    if yolo_count:
      from .yolo_r01_j03 import run as run_yolo
      # Use the same final zoom as the original replay after R01 alignment.
      keys.check()
      log({'event':'yolo_start','target':yolo_target})
      if run_yolo(stop_at=yolo_target,auto_start=True,show_overlay=show_overlay,
                  r05_exit=bool(yolo_target == 'J02' and replay_routes and replay_routes[0][1] in ('R05','R06')),
                  keep_serial=True,debug_run=debug_run,capture_session=capture_session) is not True:
        raise RuntimeError(yolo_target+' YOLO 이동 실패')
      keys.check()
      log({'event':'yolo_complete','target':yolo_target})
      if replay_routes:
        overlay = Overlay(GAME_REGION,enabled=show_overlay)
        log({'event':'replay_handoff','source':yolo_target,
             'target':replay_routes[0][1]})
    run_sequence(replay_routes,align,replay,start_aligned=bool(yolo_count))
    log({'result':'route_complete','target':route_path[-1],'note':'click_wait 및 replay_only 방식은 실제 도착 미검증'})
    overlay.show('COMPLETE',route_label,[click_area_box()])
    return True
  except Exception as exc:
    log({'result':'stopped','error':str(exc),'traceback':traceback.format_exc()})
    return False
  finally:
    try:
      if serial_used:
        try:
          send_state(0)
        except Exception as exc:
          log({'event':'release_failed','error':str(exc)})
        # finally:
        #   close_serial()
    finally:
      try:
        overlay.close()
      finally:
        capture_session.close()
      print('진단 파일:',debug_run)


def main():
  parser = argparse.ArgumentParser(description='녹화된 웨이포인트 자동 이동')
  parser.add_argument('--no-overlay',action='store_true')
  parser.add_argument('--existing-refs-only',action='store_true',help='영상 신규 후보 레퍼런스 사용 안 함')
  parser.add_argument('--goal',help='도착 웨이포인트 (예: R10)')
  parser.add_argument('--dungeon',default=data_paths.DEFAULT_DUNGEON,help='던전 데이터 폴더 ID')
  args = parser.parse_args()
  return live(not args.no_overlay,not args.existing_refs_only,args.goal,dungeon_id=args.dungeon)


if __name__=='__main__':
  raise SystemExit(0 if main() else 1)



