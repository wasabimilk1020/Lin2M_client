# -*- coding: utf-8 -*-
"""R01 floor alignment and R01-J01-J02 replay."""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path
from debug_cleanup import new_debug_run

from waypoint_navigation import dungeon_paths as data_paths
from ..paths import ROOT

import cv2
import numpy as np

BASE = Path(__file__).resolve().parent
REF_DIR = data_paths.REFS / 'route_floor_refs'
if not (REF_DIR / 'far16.png').exists():
  REF_DIR = ROOT / 'waypoint_navigation' / 'r01_floor_refs'
CALIBRATION = data_paths.MAPS / 'r01_floor_position.json'
ROUTE_FILE = data_paths.RECORDINGS / 'r01_j01_route.json'
START_TOLERANCE = 7.0
PLAYER_FOOT = (640, 415)
FORWARD_AXIS = (.46, -1.)
RIGHT_AXIS = (1., .48)
TOLERANCE = .15
MAX_VISUAL_MOVES = 12
MAX_MAP_MOVES = 8
MAX_SECONDS = 120
MIN_INLIERS = 12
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
  def __init__(self):
    if hasattr(cv2, 'SIFT_create'):
      self.sift = cv2.SIFT_create(nfeatures=0, contrastThreshold=.012)
    else:
      self.sift = cv2.xfeatures2d.SIFT_create(nfeatures=0, contrastThreshold=.012)
    self.mask = scene_mask()
    self.matcher = cv2.BFMatcher(cv2.NORM_L2)
    self.refs = []
    for name, center, ellipse_center, axes, angle in REFERENCES:
      image = cv2.imread(str(REF_DIR / (name+'.png')), cv2.IMREAD_GRAYSCALE)
      mask = cv2.imread(str(REF_DIR / (name+'_mask.png')), cv2.IMREAD_GRAYSCALE)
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
                                'label':'R01 FLOOR | {} pts'.format(count),'color':'#60cfff'}]})
    if not results:
      return None
    best = max(results,key=lambda r:r['counts'])
    # References that predict incompatible centers are not safe movement targets.
    if any(np.linalg.norm(np.array(r['center'])-best['center'])>max(30,best['width']*.20) for r in results):
      return None
    return best


def command(result):
  lateral,forward = result['lateral'],result['forward']
  tolerance = result.get('tolerance',TOLERANCE)
  if abs(lateral)<=tolerance and abs(forward)<=tolerance:
    return None,'centered'
  key = ('w' if forward>tolerance else 's' if forward<-tolerance else '') + ('d' if lateral>tolerance else 'a' if lateral<-tolerance else '')
  ms = 180 if max(abs(lateral),abs(forward))<.30 else 300 if max(abs(lateral),abs(forward))<.8 else 450
  return (key,ms),'move'


def debug_image(frame,result,show_click_area=False):
  image = frame.copy()
  if show_click_area:
    cv2.polylines(image,[CLICK_AREA],True,(80,229,138),2)
  cv2.circle(image,PLAYER_FOOT,7,(255,255,0),2)
  if result is not None:
    x1,y1,x2,y2 = result['boxes'][0]['rect']
    center = tuple(np.rint(result['center']).astype(int))
    cv2.rectangle(image,(x1,y1),(x2,y2),(255,200,60),2)
    cv2.arrowedLine(image,PLAYER_FOOT,center,(255,200,60),2)
    for p in result['points']:
      cv2.circle(image,tuple(np.rint(p).astype(int)),2,(0,255,0),-1)
  return image


def route_events(recorder, route):
  return recorder.validate_route(route)


def near_junction(nav, grid, stages, edge, pos, following=None):
  goals = stages.goals(nav, grid, edge, following)
  index, offset = nav.progress(edge['path'], pos)
  return (nav.goal_distance(pos, goals)<=stages.CORRECTION_MAX_DISTANCE
          and offset<=15 and index>=max(edge.get('entry_index',0),edge['exit_index']-12))


def save_route(path, route):
  path.parent.mkdir(parents=True,exist_ok=True)
  tmp = path.with_suffix('.tmp')
  tmp.write_text(json.dumps(route,ensure_ascii=False,indent=2),encoding='utf-8')
  tmp.replace(path)


def load_first_route(recorder, stages):
  if not ROUTE_FILE.exists():
    raise RuntimeError('R01 → J01 녹화 없음: 먼저 4번으로 녹화하세요.')
  route = json.loads(ROUTE_FILE.read_text(encoding='utf-8'))
  if route.get('segment')!='R01_J01' or route.get('j01_confirmed') is not True:
    raise ValueError('R01 문양 출발 녹화가 아닙니다.')
  stages.point(route['start'])
  stages.point(route['end'])
  route_events(recorder,route)
  return route


def live(mode, show_overlay, click_target='R01'):
  import pyautogui
  from waypoint_navigation import c01_route as recorder
  from waypoint_navigation import waypoint_navigation as nav
  from . import junction_arrival as stages
  from . import junction_visual as floor
  from waypoint_navigation.settings import GAME_REGION
  from waypoint_navigation.debug_overlay import Overlay
  from serial_comm import keyboard,keyboard_combo,send_and_wait,close_serial,startClick
  cv2.setNumThreads(3)
  detector = Detector()
  route = second_route = None
  junction_detector = None
  candidate_detectors = {}
  if mode in ('record','replay','chain') or (mode=='click' and click_target!='R01'):
    floor.ALIGN_TOLERANCE = .15
    junction_detector = floor.FloorDetector(detector.sift,PLAYER_FOOT,FORWARD_AXIS)
  if mode == 'click' and click_target != 'R01':
    from .waypoint_click_route import load_candidate_detectors, detect_floor
    candidate_detectors = load_candidate_detectors()
  if mode in ('replay','chain'):
    route = load_first_route(recorder,stages)
  if mode=='chain':
    second_path = data_paths.RECORDINGS / 'j01_j02_route.json'
    second_route = json.loads(second_path.read_text(encoding='utf-8'))
    if second_route.get('segment')!='J01_J02' or second_route.get('j02_confirmed') is not True:
      raise ValueError('기존 6번 테스트에는 지도 좌표가 포함된 기존 J01 → J02 녹화가 필요합니다.')
    stages.point(second_route['start'])
    stages.point(second_route['end'])
    route_events(recorder,second_route)
    print('J02 재현 파일:',second_path.name)
  if mode!='click':
    full_map,_,grid,clearance,nodes,_ = nav.load_data()
    nav.position.MAP_REGION = nav.MAP_REGION
    room = nodes['R01']['start_cells']
    area = np.zeros_like(grid,dtype=bool)
    for x,y in room:
      area[y,x] = True
  run_dir = new_debug_run()
  overlay = Overlay(GAME_REGION,enabled=show_overlay)
  serial_used = False
  seq = 0
  keys = None
  def log(info):
    print(info)
    with (run_dir/'result.jsonl').open('a',encoding='utf-8') as f:
      f.write(json.dumps(info,ensure_ascii=False)+'\n')
  def capture_map(room_only=True):
    nonlocal serial_used
    keys.check()
    serial_used = True
    overlay.show('MAP CHECK','R01' if room_only else 'Junction position')
    with overlay.hidden():
      pos = nav.position.capture_position(full_map,str(run_dir/('map_%03d_%d.png'%(seq,time.time_ns()))))
    keys.check()
    snap = nav.nearest_open(grid,pos)
    if room_only and snap not in room:
      raise RuntimeError('R01 시작 방 밖: {}'.format(pos))
    log({'event':'map_position','position':pos})
    return pos
  def observe(junction_target=None):
    nonlocal seq
    keys.check()
    started = time.monotonic()
    with overlay.hidden():
      im = pyautogui.screenshot(region=GAME_REGION)
    if abs(im.width/im.height-16/9)>.06:
      raise ValueError('GAME_REGION 비율 확인')
    frame = cv2.resize(cv2.cvtColor(np.asarray(im),cv2.COLOR_RGB2BGR),(1280,720),interpolation=cv2.INTER_AREA)
    if mode == 'click' and junction_target:
      result, _ = detect_floor(junction_target, frame, detector, junction_detector, candidate_detectors)
    else:
      result = junction_detector.detect(frame) if junction_target else detector.detect(frame)
    keys.check()
    seq += 1
    name = junction_target or 'R01'
    info = {'event':'floor_scan','target':name,'frame':seq,'match':result is not None,'processing_ms':round((time.monotonic()-started)*1000)}
    if result is not None:
      info.update({k:v for k,v in result.items() if k not in ('points','boxes')})
      action,status = (command if mode == 'click' else floor.command if junction_target else command)(result)
      info.update(action=action,status=status)
      if mode=='click':
        x,y = map(int,np.rint(result['center']))
        allowed = click_allowed(result['center'])
        info['click_allowed'] = allowed
        boxes = [click_area_box()] + result['boxes'] + [
          {'rect':[x-5,y-5,x+5,y+5], 'label':'CENTER ({},{})'.format(x,y), 'color':'#ffcf48'}]
        overlay.show('SIFT FLOOR',name+' | '+status.upper()+' | '+('CLICK OK' if allowed else 'CLICK BLOCKED'),boxes)
      else:
        overlay.show('SIFT FLOOR',name+' | '+status.upper(),result['boxes'])
    else:
      overlay.show('SCAN',name+' floor not found',[click_area_box()] if mode=='click' else None)
    log(info)
    cv2.imwrite(str(run_dir/('%03d_raw.png'%seq)),frame)
    cv2.imwrite(str(run_dir/('%03d_match.jpg'%seq)),debug_image(frame,result,mode=='click'))
    return result
  def move(key,ms,visual,target_name='R01'):
    nonlocal serial_used
    keys.check()
    serial_used = True
    overlay.show('SIFT FLOOR' if visual else 'MAP MOVE','{} | {} {}ms'.format(target_name,key.upper(),ms),overlay.state['boxes'] if visual else [])
    log({'event':'floor_move' if visual else 'map_move','target':target_name,'key':key,'ms':ms})
    if len(key)>1:
      keyboard_combo(key,ms)
    else:
      keyboard(key,ms)
    keys.check()
    time.sleep(.22 if visual else nav.MOVE_SETTLE)
  def send_state(mask):
    nonlocal serial_used
    serial_used = True
    send_and_wait('16!{}'.format(mask),timeout=.75)

  def correct_junction(edge,current,following=None):
    name = edge['target']
    def verify(before,ms,step):
      return nav.capture_verified(full_map,grid,lambda fm,filename: capture_map(False),before,ms)
    def correction_move(key,ms):
      move(key,ms,False,name)
    if near_junction(nav,grid,stages,edge,current,following):
      def floor_log(info):
        log(dict(info,target=name))
      total,status = floor.align(lambda: observe(name),lambda key,ms: move(key,ms,True,name),floor_log)
      if total:
        current = verify(current,total,0)
      log({'event':'floor_result','target':name,'status':status,'movement_ms':total,'position':current})
      if status=='centered' and near_junction(nav,grid,stages,edge,current,following):
        return current
    log({'event':'floor_map_fallback','target':name,'position':current})
    return stages.correct_arrival(nav,grid,clearance,nodes,edge,current,correction_move,verify,log,following=following)

  def replay(segment,recorded,start,edge,following=None):
    if not stages.close_to(start,recorded['start'],START_TOLERANCE):
      raise RuntimeError('{} 녹화 시작점과 {:.2f}px 차이: 재현 중단'.format(segment,nav.distance(start,recorded['start'])))
    events,duration = route_events(recorder,recorded)
    overlay.show('REPLAY',segment)
    log({'event':'replay_start','segment':segment,'position':start,'duration_ms':duration})
    with recorder.timer_resolution():
      late = recorder.replay_events(events,duration,send_state,keys.check)
      send_state(0)
    time.sleep(nav.MOVE_SETTLE)
    raw = capture_map(False)
    log({'event':'replay_raw_end','target':edge['target'],'position':raw})
    end = correct_junction(edge,raw,following)
    log({'result':'arrived','target':edge['target'],'position':end,'raw_end':raw,
         'end_error_px':round(nav.distance(end,recorded['end']),2),'max_schedule_late_ms':late})
    return end

  def after_alignment(start):
    if mode=='align':
      return
    edge = nodes['R01']['segments']['J01']
    if mode=='record':
      overlay.show('RECORD READY','F8 start | F9 stop at J01 floor center')
      print('R01 문양 중앙 정렬 완료. 움직이지 말고 F8 → 직접 J01 문양 중앙까지 이동 → 키 해제 후 F9.')
      with recorder.timer_resolution():
        recorder.wait_for_start(keys)
        overlay.show('RECORD','R01 -> J01 | F9 stop')
        events,duration = recorder.record_events(keys)
      candidate = {'version':1,'segment':'R01_J01','recorded_at':datetime.now().isoformat(timespec='seconds'),
                   'start':list(start),'end':None,'duration_ms':duration,'events':events,'j01_confirmed':False}
      save_route(run_dir/'recording.json',candidate)
      deadline = time.monotonic()+10
      while keys.mask() or keys.down(recorder.F9):
        keys.check()
        if time.monotonic()>=deadline:
          raise RuntimeError('이동 키/F9 해제 대기 초과')
        time.sleep(.01)
      time.sleep(nav.MOVE_SETTLE)
      end = capture_map(False)
      candidate['end'] = list(end)
      save_route(run_dir/'recording.json',candidate)
      if not near_junction(nav,grid,stages,edge,end,'J02'):
        raise RuntimeError('J01 근처가 아님: 녹화 미확정')
      result = observe('J01')
      if result is None or floor.command(result)[1]!='centered':
        raise RuntimeError('J01 문양 중앙 미확인: 녹화 미확정 (진단 폴더에 저장)')
      candidate['j01_confirmed'] = True
      route_events(recorder,candidate)
      save_route(run_dir/'recording.json',candidate)
      if ROUTE_FILE.exists():
        (run_dir/'previous_r01_j01_route.json').write_bytes(ROUTE_FILE.read_bytes())
      save_route(ROUTE_FILE,candidate)
      log({'result':'recorded','start':start,'end':end,'route':ROUTE_FILE.name,'duration_ms':route_events(recorder,candidate)[1]})
      return
    end = replay('R01 -> J01',route,start,edge,'J02')
    if mode=='chain':
      replay('J01 -> J02',second_route,end,nodes['J01']['segments']['J02'])

  try:
    if mode=='click':
      print('{} 문양이 보이는 위치에서 시작. 북쪽 고정, 자동 사냥/탑승 해제, 지도 닫기. 5초 내 게임 창 활성화. F12 중단.'.format(click_target))
    else:
      print('R01 시작 방, 북쪽 고정, 자동 사냥/탑승 해제, 지도 닫기. 5초 내 게임 창 활성화. F12 중단.')
    time.sleep(5)
    keys = recorder.WindowsKeys()
    keys.check()
    if mode=='detect':
      while True:
        observe()
        time.sleep(.4)
    if mode=='click':
      target = None if click_target=='R01' else click_target
      approach_moves = 0
      gx,gy,gw,gh = GAME_REGION
      while True:
        result = observe(target)
        if result is None:
          time.sleep(.4)
          continue
        cx,cy = result['center']
        x = gx+int(round(cx*gw/1280))
        y = gy+int(round(cy*gh/720))
        # Recheck the actual rounded click in normalized game coordinates.
        actual = ((x-gx)*1280/gw,(y-gy)*720/gh)
        if click_allowed((cx,cy)) and click_allowed(actual):
          break
        # Use R01's bidirectional command for short approach only, not arrival.
        action,_ = command(result)
        if action is None:
          raise RuntimeError('클릭 금지 영역 접근 방향 미확인: 클릭하지 않고 종료')
        key,ms = action
        log({'event':'click_approach','target':click_target,'center':result['center'],
             'attempt':approach_moves+1,'key':key,'ms':min(ms,300)})
        move(key,min(ms,300),True,click_target)
        approach_moves += 1
      if not (gx<=x<gx+gw and gy<=y<gy+gh):
        raise RuntimeError('클릭 좌표가 게임 영역 밖')
      overlay.show('FLOOR CLICK','{} | ({},{})'.format(click_target,x,y),overlay.state['boxes'])
      log({'event':'floor_click','target':click_target,'center':result['center'],'screen_click':[x,y]})
      keys.check()
      serial_used = True
      startClick(x,y,0,0)
      cursor = pyautogui.position()
      log({'event':'floor_click_ack','cursor':[cursor[0],cursor[1]]})
      # Observe the result without additional clicks or movement commands.
      for _ in range(5):
        deadline = time.monotonic()+1
        while time.monotonic()<deadline:
          keys.check()
          time.sleep(.05)
        result = observe(target)
      status = 'not_found' if result is None else command(result)[1]
      log({'result':'click_test_complete','target':click_target,'status':status,'click_count':1,'approach_moves':approach_moves})
      return
    serial_used = True
    send_and_wait('16!0',timeout=.75)
    pos = capture_map()
    if mode=='calibrate':
      # User manually stands at marker center before running this mode.
      temp = CALIBRATION.with_suffix('.tmp')
      temp.write_text(json.dumps({'position':list(pos)},indent=2),encoding='utf-8')
      temp.replace(CALIBRATION)
      log({'result':'calibrated','position':pos})
      return
    target = None
    if CALIBRATION.exists():
      target = tuple(json.loads(CALIBRATION.read_text(encoding='utf-8'))['position'])
      if len(target)!=2 or nav.nearest_open(grid,target) not in room:
        raise ValueError('저장된 문양 좌표가 R01 밖')
    pos_valid = True
    deadline = time.monotonic()+MAX_SECONDS
    visual_moves = map_moves = 0
    previous = None
    stalls = 0
    centered = 0
    # No blind movement: map fallback requires a manually calibrated marker.
    while time.monotonic()<deadline:
      result = observe()
      if result is not None:
        action,status = command(result)
        if status=='centered':
          centered += 1
          if centered<2:
            time.sleep(.15)
            continue
          end = capture_map()
          if target is not None and nav.distance(end,target)>9:
            raise RuntimeError('문양 정렬 좌표와 저장된 문양 좌표 불일치: {}'.format(end))
          log({'result':'centered','position':end,'visual_moves':visual_moves,'map_moves':map_moves})
          after_alignment(end)
          return
        centered = 0
        error = float(np.hypot(result['lateral'],result['forward']))
        stalls = stalls+1 if previous is not None and error>=previous-.025 else 0
        previous = error
        if stalls<2:
          if visual_moves>=MAX_VISUAL_MOVES:
            raise RuntimeError('문양 이동 횟수 초과')
          move(*action,visual=True)
          visual_moves += 1
          pos_valid = False
          continue
        log({'event':'visual_stalled'})
      else:
        centered = 0
      previous = None
      stalls = 0
      if target is None:
        raise RuntimeError('문양 미검출/정체: 3번으로 문양 중심 지도 좌표를 먼저 저장하세요.')
      if map_moves>=MAX_MAP_MOVES:
        raise RuntimeError('지도 재탐색 횟수 초과')
      if not pos_valid:
        pos = capture_map()
        pos_valid = True
      start = nav.nearest_open(grid,pos)
      goal = nav.nearest_open(grid,target)
      if nav.distance(pos,target)<=4:
        # At the calibrated target, look again before giving up. Never declare
        # centered from a map reading alone in this experiment.
        for _ in range(2):
          time.sleep(.25)
          if observe() is not None:
            break
        else:
          raise RuntimeError('저장된 문양 근처에서도 미검출: 추가 이동 없이 정지')
        map_moves += 1
        continue
      if start==goal:
        raise RuntimeError('문양 근처 지도 해상도 한계: 정지')
      path = nav.grid_search(grid,clearance,start,{goal},area)
      if not path or len(path)<2:
        raise RuntimeError('R01 내부 지도 보조 경로 없음')
      key,ms,_ = nav.next_command(path,pos,nav.INITIAL_SPEED)
      move(key,min(500,ms),visual=False)
      map_moves += 1
      pos_valid = False
    raise RuntimeError('정렬 제한 시간 초과')
  except Exception as exc:
    log({'result':'stopped','error':str(exc)})
  finally:
    try:
      if serial_used:
        try:
          send_and_wait('16!0',timeout=.75)
        except Exception as exc:
          log({'event':'release_failed','error':str(exc)})
        finally:
          close_serial()
    finally:
      overlay.close()
      print('진단 파일:',run_dir)


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument('--no-overlay',action='store_true')
  args = parser.parse_args()
  choice = input('1. 문양 인식만 / 2. 문양 중앙 정렬 / 3. 문양 중앙 지도 좌표 저장 / 4. R01→J01 녹화 / 5. J01까지 재현 / 6. J02까지 연속 재현 / 7. 문양 중앙 클릭 테스트 : ').strip()
  modes = {'1':'detect','2':'align','3':'calibrate','4':'record','5':'replay','6':'chain','7':'click'}
  if choice not in modes:
    return
  if choice=='7':
    target = input('테스트 위치 (1. R01 / 2. J01 / 3. J02 / 4. J03 / 5. J06 / 6. R12 / 7. R18 / 8. R06): ').strip()
    targets = {'1':'R01','2':'J01','3':'J02','4':'J03','5':'J06','6':'R12','7':'R18','8':'R06'}
    if target not in targets:
      return
    live('click',not args.no_overlay,targets[target])
  else:
    live(modes[choice],not args.no_overlay)


if __name__=='__main__':
  main()
