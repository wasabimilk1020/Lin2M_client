"""Dungeon 02 YOLO test route: R01 -> J01 -> R02 -> R03 -> R04."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
from pathlib import Path
import time
import traceback

DUNGEON = Path(__file__).resolve().parents[1]
ROOT = DUNGEON.parents[1]
WEIGHTS = DUNGEON / 'models' / 'runs' / 'r01_j01' / 'weights' / 'best.pt'
EXT_WEIGHTS = DUNGEON / 'models' / 'runs' / 'j01_r03' / 'weights' / 'best.pt'

# Normal movement settings; all times in seconds, screen coordinates at 1280x720.
S_TO_JUNCTION = 10.0
JUNCTION_SCAN_AFTER = 5.5
D_AFTER_JUNCTION = 5.0  # Legacy J01-only test.
D_TO_DIAMOND = 35.0
FIRST_DIAMOND_SCAN_AFTER = 3.0
DIAMOND_SCAN_AFTER = 7.5
DIAMOND_BYPASS_CLEARANCE = 35.0
D_AFTER_DIAMOND = 4.0
CURVE_SECONDS = 5.0
CURVE_S_OFF = .6
CURVE_S_ON = .4
S_TO_CORNER = 8.0
CORNER_SCAN_AFTER = 6.0
R03_RIGHT_OFFSET = 35.0
R03_RIGHT_TOLERANCE = 25.0
R03_A_AFTER_ALIGN = 0.5
S_TO_R04 = 15.0
R04_SCAN_AFTER = 11.0
LANDMARK_CENTER_RATIO = .30
PILLAR_CLEARANCE = 35
PILLAR_LOOKAHEAD = 230
CONFIDENCE = .40
LANE_EDGE_MARGIN = 20  # Pixels inside each stripe's inner edge.
LANE_SINGLE_RATIO = .30
LANE_PAIR_GRACE = .40
LANE_SEARCH_SECONDS = 2.5
TRIANGLE_CENTER_RATIO = .40
JUNCTION_CENTER_RATIO = .15
PLAYER_FOOT = (640, 415)
SCAN_INTERVAL = .20
MAX_SCAN_SECONDS = 1.5
BLIND_SCAN_SECONDS = 2.0
ALIGN_SECONDS = 8.0
MAX_LOST_SCANS = 3
HEARTBEAT = .4
IMGSZ = 512
NAMES = ('lane_stripe', 'triangle', 'junction_right')
EXT_NAMES = ('diamond_ornament','left_corner_triangle','large_ornament','pillar_body','pillar_base')
EXT_COLORS = ((75,202,255),(255,233,76),(255,128,204),(89,121,255),(130,239,116))
MASKS = {'': 0, 'w': 1, 'a': 2, 's': 4, 'd': 8, 'wa': 3, 'as': 6, 'wd': 9, 'ds': 12}
COLORS = ((255, 221, 22), (83, 231, 255), (211, 115, 247))


def center(box):
  return ((box[0]+box[2])/2, (box[1]+box[3])/2)


def target_command(stage, detections):
  """Return target, direction, and tolerance; None means no valid target."""
  cls = NAMES.index(stage)
  candidates = [b for b in detections if int(b[5]) == cls and b[4] >= CONFIDENCE]
  px, py = PLAYER_FOOT
  if stage == 'lane_stripe':
    # Both floor strips are needed to confirm entry into the safe area.
    if len(candidates) != 2:
      return None
    left, right = sorted(candidates, key=lambda b: center(b)[0])
    span = center(right)[0]-center(left)[0]
    # The stripes can be detected at different heights. Use their inner edges.
    safe_left = left[2]+LANE_EDGE_MARGIN
    safe_right = right[0]-LANE_EDGE_MARGIN
    if not 200 <= span <= 850 or safe_left >= safe_right:
      return None
    x = (safe_left+safe_right)/2
    tolerance = (safe_right-safe_left)/2
    return (x, py), 'd' if px < safe_left else 'a' if px > safe_right else '', tolerance

  if stage == 'junction_right':
    candidates = [b for b in candidates if center(b)[0] > px+25 and b[3]-b[1] >= 150]
  if len(candidates) != 1:
    return None
  box = candidates[0]
  x, y = center(box)
  height = box[3]-box[1]
  # Preserve the lane's lateral alignment. Triangle is only a timing reference;
  # J01 is a true turn point and needs a much tighter north/south tolerance.
  tolerance = (max(60, height*TRIANGLE_CENTER_RATIO) if stage == 'triangle'
               else max(18, height*JUNCTION_CENTER_RATIO))
  return (x, y), 's' if y-py > tolerance else 'w' if py-y > tolerance else '', tolerance


def single_lane_target(detections):
  candidates = [b for b in detections if int(b[5]) == 0 and b[4] >= CONFIDENCE]
  if len(candidates) != 1:
    return None
  box = candidates[0]
  x, _ = center(box)
  px, py = PLAYER_FOOT
  tolerance = (box[2]-box[0])*LANE_SINGLE_RATIO
  if tolerance <= 0:
    return None
  key = 'd' if x-px > tolerance else 'a' if px-x > tolerance else 's'
  return (x, py), key, tolerance


def landmark_command(stage, detections):
  """Steer to the visible landmark, or beside it for R03."""
  cls = EXT_NAMES.index(stage)
  candidates = [b for b in detections if int(b[5]) == cls and b[4] >= CONFIDENCE]
  if len(candidates) != 1:
    return None
  x1,y1,x2,y2 = candidates[0][:4]
  width,height = x2-x1,y2-y1
  if width < 24 or height < 24:
    return None
  px,py = PLAYER_FOOT
  # R04 is a large room floor: aim at the visible near edge, not its hidden center.
  x = x1+width*(.35 if stage == 'large_ornament' else .5)
  y = y1+height*.5
  ratio = .25 if stage == 'diamond_ornament' else LANDMARK_CENTER_RATIO
  tx = min(width*.33, max(22.,width*ratio))
  ty = min(height*.40, max(25.,height*.35))
  if stage == 'left_corner_triangle':
    x = x2+R03_RIGHT_OFFSET
    tx = R03_RIGHT_TOLERANCE
  horizontal = 'd' if px < x-tx else 'a' if px > x+tx else ''
  vertical = 's' if py < y-ty else 'w' if py > y+ty else ''
  key = {'dw':'wd','aw':'wa'}.get(horizontal+vertical,horizontal+vertical)
  return (x,y),key,(tx,ty)


def pillar_command(detections, previous_side=''):
  """South by default, avoid the projected pillar footprint with a stable side choice."""
  px,py = PLAYER_FOOT
  bases = [b for b in detections if int(b[5]) == 4 and b[4] >= CONFIDENCE]
  bodies = [b for b in detections if int(b[5]) == 3 and b[4] >= CONFIDENCE]
  ahead = [b for b in bases if b[3] >= py-45 and b[1] <= py+PILLAR_LOOKAHEAD]
  # When a base is cropped by the bottom/UI, use the visible shaft conservatively.
  for body in bodies:
    if body[3] < py-15:
      continue
    if not any(min(body[2],b[2]) > max(body[0],b[0]) for b in bases):
      ahead.append(body)
  threats = [b for b in ahead if b[0]-PILLAR_CLEARANCE <= px <= b[2]+PILLAR_CLEARANCE]
  if not threats:
    return 's','',None
  left = min(b[0] for b in threats)-PILLAR_CLEARANCE
  right = max(b[2] for b in threats)+PILLAR_CLEARANCE
  # Extend the proposed bypass past any neighbouring pillar on the same side.
  for _ in ahead:
    for b in ahead:
      if b[0]-PILLAR_CLEARANCE <= left <= b[2]+PILLAR_CLEARANCE:
        left = min(left,b[0]-PILLAR_CLEARANCE-1)
      if b[0]-PILLAR_CLEARANCE <= right <= b[2]+PILLAR_CLEARANCE:
        right = max(right,b[2]+PILLAR_CLEARANCE+1)
  choices = {side:x for side,x in (('a',left),('d',right)) if 60 <= x <= 1220}
  if not choices:
    return '','',None
  side = previous_side if previous_side in choices else min(choices,key=lambda k:abs(choices[k]-px))
  close = any(b[1] <= py+75 for b in threats)
  key = side if close else ('as' if side == 'a' else 'ds')
  return key,side,((choices[side],py),key,(20.,30.))


def map_arrived(position, route, target='J01'):
  segment = next(s for s in route['segments'] if s['to'] == target)
  x, y = position
  cell = [int(x)//route['cell_size_px'], int(y)//route['cell_size_px']]
  return segment['map_arrival'] == 'exact_exit_cells' and cell in segment['exit']


def run(device=0, weights=None, auto_start=False, show_overlay=True, target='R04',
        extension_weights=None, south_seconds=0., hwnd=None):
  import cv2
  import numpy as np
  from log_context import log_event
  from serial_comm import send_and_wait, close_serial
  from waypoint_navigation import c01_route as recorder
  from waypoint_navigation.debug_overlay import Overlay
  from waypoint_navigation.game_capture import YoloCapture
  from waypoint_navigation.settings import GAME_REGION, MAP_REGION
  from yolo_navigation.model_cache import load_model
  from yolo_navigation.scan_timing import predict, scan_times

  if target not in ('J01','R02','R03','R04','pillar_test') or south_seconds < 0:
    raise ValueError('잘못된 테스트 목표 또는 남쪽 이동 시간')
  if target == 'pillar_test' and south_seconds <= 0:
    raise ValueError('pillar_test는 --south-seconds가 필요합니다.')
  if target != 'pillar_test' and south_seconds:
    raise ValueError('--south-seconds는 pillar_test에서만 사용합니다. R04 이동 시간은 S_TO_R04를 수정하세요.')
  model_path = Path(weights) if weights else WEIGHTS
  ext_path = Path(extension_weights) if extension_weights else EXT_WEIGHTS
  model = ext_model = None
  active_names,active_colors = NAMES,COLORS
  if target != 'pillar_test':
    model = load_model(model_path, device)
    if tuple(model.names[i] for i in range(len(model.names))) != NAMES:
      raise ValueError(f'잘못된 YOLO 클래스: {model.names}')
  if target != 'J01':
    if not ext_path.is_file():
      raise FileNotFoundError(f'새 문양 학습 후 모델을 준비하세요: {ext_path}')
    ext_model = load_model(ext_path, device)
    if tuple(ext_model.names[i] for i in range(len(ext_model.names))) != EXT_NAMES:
      raise ValueError(f'잘못된 추가 YOLO 클래스: {ext_model.names}')
  debug_run = ROOT / 'debug' / DUNGEON.name / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
  run_dir = debug_run / ('r03_r04' if target == 'pillar_test' else 'r01_j01')
  run_dir.mkdir(parents=True)
  log_event('navigation', 'DEBUG_CREATED', dungeon_id=DUNGEON.name, goal=target,
            path=str(debug_run), result_file=str(debug_run/'result.jsonl'))
  keys = recorder.WindowsKeys()
  overlay = Overlay(GAME_REGION, enabled=show_overlay)
  capture_session = YoloCapture(GAME_REGION, hwnd=hwnd)
  mask, last_send, serial_used, seq = 0, 0., False, 0
  lane_search_seconds = 0.

  def log(event, **data):
    info = dict(event=event, time=datetime.now().isoformat(timespec='milliseconds'),
                dungeon_id=DUNGEON.name, debug_segment=run_dir.name, **data)
    print(info, flush=True)
    with (debug_run/'result.jsonl').open('a', encoding='utf-8') as f:
      f.write(json.dumps(info, ensure_ascii=False)+'\n')
    if event == 'capture_backend':
      log_event('navigation', 'CAPTURE_BACKEND', data.get('backend'), dungeon_id=DUNGEON.name,
                reason=data.get('reason'), attempt_count=data.get('attempt_count'),
                startup_ms=data.get('startup_ms'), result_file=str(debug_run/'result.jsonl'))
    if event == 'waypoint_ready':
      log_event('navigation', 'WAYPOINT_READY', dungeon_id=DUNGEON.name, target=data.get('target'),
                method=data.get('method'), arrival_verified=data.get('arrival_verified'))
    if event in ('stopped','complete'):
      log_event('navigation', 'ROUTE_END', event, dungeon_id=DUNGEON.name, goal=target,
                error=data.get('error'), arrival_verified=data.get('arrival_verified'),
                result_file=str(debug_run/'result.jsonl'))


  def set_key(key='', force=False):
    nonlocal mask, last_send, serial_used
    value = MASKS[key]
    if force or value != mask or (value and time.monotonic()-last_send >= HEARTBEAT):
      serial_used = True
      send_and_wait(f'16!{value}', timeout=.75)
      if value != mask:
        log('key', key=key or 'STOP', mask=value)
      mask, last_send = value, time.monotonic()

  def hold(key, seconds, stage):
    log('timed_move', stage=stage, key=key, seconds=seconds)
    overlay.show(stage, f'{key.upper()} {seconds:.1f}s')
    keys.check()
    set_key(key)
    end = time.monotonic()+seconds
    while time.monotonic() < end:
      keys.check()
      set_key(key)
      time.sleep(max(0., min(.025, end-time.monotonic())))
    # No stop at the transition into scanning; caller changes the key if needed.
    return end

  def curve():
    if CURVE_SECONDS <= 0 or CURVE_S_OFF <= 0 or CURVE_S_ON <= 0:
      raise ValueError('잘못된 커브 입력 시간')
    log('curve_start',seconds=CURVE_SECONDS,s_off=CURVE_S_OFF,s_on=CURVE_S_ON)
    overlay.show('R02 -> curve',f'D + S pulse {CURVE_SECONDS:.1f}s')
    start = time.monotonic()
    end = start+CURVE_SECONDS
    cycle = CURVE_S_OFF+CURVE_S_ON
    while time.monotonic() < end:
      keys.check()
      elapsed = time.monotonic()-start
      set_key('d' if elapsed % cycle < CURVE_S_OFF else 'ds')
      time.sleep(max(0.,min(.025,end-time.monotonic())))
    log('curve_end',seconds=round(time.monotonic()-start,3))

  def observe():
    started = time.monotonic()
    frame = capture_session.grab(overlay)
    captured = time.monotonic()
    timing = {}
    result = predict(model, timing, source=frame, imgsz=IMGSZ, conf=CONFIDENCE,
                     device=device, verbose=False)
    boxes = result.boxes.data.cpu().tolist()
    return frame, boxes, scan_times(started, captured, time.monotonic(), timing)

  def scan(worker, active, move_deadline=None):
    future = worker.submit(observe)
    deadline = time.monotonic()+MAX_SCAN_SECONDS
    try:
      while not future.done():
        keys.check()
        if time.monotonic() >= deadline:
          raise RuntimeError('이동 중 YOLO 스캔 지연')
        set_key(active if move_deadline is None or time.monotonic() < move_deadline else '')
        time.sleep(.015)
      keys.check()
      frame, boxes, timing = future.result()
      if timing['total_ms'] > MAX_SCAN_SECONDS*1000:
        raise RuntimeError(f"YOLO 스캔 지연: {timing['total_ms']/1000:.2f}s")
      return frame, boxes, timing
    except BaseException:
      set_key('')
      raise

  def mark(stage, frame, boxes, target, active, timing, lane_mode=None):
    nonlocal seq
    seq += 1
    log('yolo_timing', frame=seq, mode=stage, **timing)
    marks = []
    drawn = frame.copy()
    for box in boxes:
      cls = int(box[5])
      rect = list(map(round, box[:4]))
      label = f'{active_names[cls]} {box[4]:.0%}'
      color = active_colors[cls]
      marks.append({'rect':rect,'label':label,'color':'#%02x%02x%02x'%color[::-1]})
      cv2.rectangle(drawn, tuple(rect[:2]), tuple(rect[2:]), color, 2)
      cv2.putText(drawn,label,(rect[0],max(20,rect[1]-5)),cv2.FONT_HERSHEY_SIMPLEX,.6,color,2)
    px,py = PLAYER_FOOT
    cv2.drawMarker(drawn,(px,py),(255,255,255),cv2.MARKER_CROSS,24,2)
    marks.append({'rect':[px-8,py-8,px+8,py+8],'label':'PLAYER','color':'#ffffff'})
    if target:
      x,y = map(round,target[0])
      if stage == 'lane_stripe':
        tolerance = target[2]
        left_x = round(target[0][0]-tolerance)
        right_x = round(target[0][0]+tolerance)
        rect = [left_x, py-12, right_x, py+12]
        single = lane_mode in ('single_align', 'single_search', 'single_timeout')
        label = 'LANE SINGLE' if single else 'LANE SAFE'
        color = (0,165,255) if single else (0,255,0)
        cv2.rectangle(drawn, tuple(rect[:2]), tuple(rect[2:]), color, 2)
        cv2.putText(drawn, label, (left_x, py-16), cv2.FONT_HERSHEY_SIMPLEX,.6,color,2)
        marks.append({'rect':rect,'label':label,'color':'#%02x%02x%02x'%color[::-1]})
      if isinstance(target[2],tuple):
        tx,ty = target[2]
        rect = [round(x-tx),round(y-ty),round(x+tx),round(y+ty)]
        cv2.rectangle(drawn,tuple(rect[:2]),tuple(rect[2:]),(0,255,0),2)
        marks.append({'rect':rect,'label':'TARGET AREA','color':'#00ff00'})
      cv2.drawMarker(drawn,(x,y),(255,0,255),cv2.MARKER_CROSS,24,2)
      marks.append({'rect':[x-8,y-8,x+8,y+8],'label':'TARGET','color':'#ff00ff'})
    mode = f' | {lane_mode}' if lane_mode else ''
    overlay.show(stage, f'{active.upper() or "STOP"} | {timing["total_ms"]:.0f}ms{mode}', marks)
    cv2.imwrite(str(run_dir/f'{seq:04d}_raw.jpg'),frame)
    cv2.imwrite(str(run_dir/f'{seq:04d}_overlay.jpg'),drawn)
    log('floor_scan', frame=seq, stage=stage, detections=boxes,
        target=target[0] if target else None, tolerance=target[2] if target else None,
        key=active or 'STOP', status=('avoiding' if target else 'clear' if active else 'blocked')
        if stage == 'pillar_avoidance' else 'centered' if target and not target[1] else
        'tracking' if target else 'not found', **({'lane_mode':lane_mode} if lane_mode else {}))

  def align(stage, initial_key='', confirmations=1, continue_key=None, approach_deadline=None):
    nonlocal lane_search_seconds
    start = next_scan = time.monotonic()
    end = start+ALIGN_SECONDS if approach_deadline is None else approach_deadline
    if start >= end:
      set_key('')
      return False
    active = initial_key
    set_key(active)
    seen = False
    misses = centered = 0
    completed = False
    last_pair_at = None
    pair_hold_until = None
    single_started = None

    def finish_single_search():
      nonlocal single_started, lane_search_seconds
      if single_started is not None:
        elapsed = min(time.monotonic()-single_started, LANE_SEARCH_SECONDS-lane_search_seconds)
        lane_search_seconds += max(0., elapsed)
        single_started = None

    log('alignment_start', stage=stage)
    with ThreadPoolExecutor(max_workers=1) as worker:
      try:
        while time.monotonic() < end:
          keys.check()
          now = time.monotonic()
          if now >= end:
            break
          move_deadline = pair_hold_until if approach_deadline is None else approach_deadline
          if single_started is not None:
            move_deadline = single_started+LANE_SEARCH_SECONDS-lane_search_seconds
            if now >= move_deadline:
              set_key('')
              log('lane_search_timeout', seconds=LANE_SEARCH_SECONDS)
              return False
          elif pair_hold_until is not None and now >= pair_hold_until:
            active = ''
            move_deadline = pair_hold_until = None
          set_key(active)
          now = time.monotonic()
          if approach_deadline is not None and now >= end:
            break
          if now < next_scan:
            time.sleep(max(0.,min(.02,next_scan-now,end-now)))
            continue
          next_scan = now+SCAN_INTERVAL
          frame, boxes, timing = scan(worker,active,move_deadline)
          if approach_deadline is not None and time.monotonic() >= end:
            set_key('')
            log('alignment_timeout',stage=stage,reason='approach_deadline')
            return False
          target = target_command(stage,boxes)
          if stage == 'lane_stripe':
            now = time.monotonic()
            if target:
              finish_single_search()
              last_pair_at = now
              pair_hold_until = None
            else:
              centered = 0  # Never count a single stripe as a successful entry.
              single = single_lane_target(boxes)
              if single and last_pair_at is not None and now-last_pair_at < LANE_PAIR_GRACE:
                # A temporary loss of one stripe must not reverse the last pair correction.
                pair_hold_until = last_pair_at+LANE_PAIR_GRACE
                set_key(active)
                mark(stage,frame,boxes,None,active,timing,'pair_hold')
                continue
              pair_hold_until = None
              if single_started is not None and now-single_started >= LANE_SEARCH_SECONDS-lane_search_seconds:
                set_key('')
                mark(stage,frame,boxes,single,'',timing,'single_timeout')
                log('lane_search_timeout', seconds=LANE_SEARCH_SECONDS)
                return False
              if single:
                seen = True
                misses = 0
                active = 's' if single_started is not None else single[1]
                if active == 's' and single_started is None:
                  if lane_search_seconds >= LANE_SEARCH_SECONDS:
                    set_key('')
                    log('lane_search_timeout', seconds=LANE_SEARCH_SECONDS)
                    return False
                  single_started = time.monotonic()
                  log('lane_search_start', target=single[0],
                      remaining_seconds=round(LANE_SEARCH_SECONDS-lane_search_seconds,3))
                set_key(active)
                mode = 'single_search' if active == 's' else 'single_align'
                mark(stage,frame,boxes,single,active,timing,mode)
                continue
              if single_started is not None:
                # Coast through brief occlusion while scanning; stop on sustained total loss.
                misses += 1
                if misses >= MAX_LOST_SCANS:
                  set_key('')
                  mark(stage,frame,boxes,None,'',timing,'single_lost')
                  return False
                set_key('s')
                mark(stage,frame,boxes,None,'s',timing,'single_search')
                continue
          if target:
            seen = True
            misses = 0
            active = target[1]
            centered = centered+1 if not active else 0
            if centered >= confirmations:
              set_key(continue_key or '')
              mark(stage,frame,boxes,target,continue_key or '',timing)
              log('alignment_ready', stage=stage, method='yolo', target=target[0],
                  **({'lane_search_seconds':round(lane_search_seconds,3)} if stage == 'lane_stripe' else {}))
              completed = True
              return True
            set_key(active)
            mark(stage,frame,boxes,target,active,timing)
          else:
            centered = 0
            misses += 1
            # Do not chase a lost or unconfirmed target indefinitely.
            if seen or stage == 'lane_stripe':
              active = ''
            if approach_deadline is None and not seen and time.monotonic()-start >= BLIND_SCAN_SECONDS:
              active = ''
              set_key(active)
              mark(stage,frame,boxes,None,active,timing)
              return False
            set_key(active)
            mark(stage,frame,boxes,None,active,timing)
            if approach_deadline is None and seen and misses >= MAX_LOST_SCANS:
              return False
        if approach_deadline is not None:
          log('alignment_timeout',stage=stage,reason='approach_deadline')
        return False
      finally:
        finish_single_search()
        if not completed or not continue_key:
          set_key('')

  def use_extension(segment):
    nonlocal model,active_names,active_colors,run_dir
    model,active_names,active_colors = ext_model,EXT_NAMES,EXT_COLORS
    run_dir = debug_run/segment
    run_dir.mkdir(parents=True,exist_ok=True)
    log('model',path=str(ext_path),classes=active_names)

  def drive_to_landmark(stage, key, total, start_scan, continue_key='',
                        avoid_obstacles=False, raise_on_failure=True):
    if not 0 <= start_scan <= total:
      raise ValueError(f'{stage}: 잘못된 이동/탐지 시간')
    log('landmark_drive_start',stage=stage,key=key,total_seconds=total,scan_after=start_scan)
    if avoid_obstacles:
      # The same frames serve both detections. Start pillar checks immediately,
      # but do not use the destination landmark before the configured time.
      set_key(key)
      start = time.monotonic()
      deadline = start+total
      landmark_scan_at = start+start_scan
      landmark_scan_enabled = False
      log('pillar_drive_start',seconds=total,key=key)
    else:
      hold(key,start_scan,stage+' initial')
      deadline = time.monotonic()+total-start_scan
    alignment_deadline = None
    active = key
    side = ''
    misses = 0
    next_scan = time.monotonic()
    # Keep the blind motion continuous, but never drive beyond its time limit.
    with ThreadPoolExecutor(max_workers=1) as worker:
      while True:
        keys.check()
        now = time.monotonic()
        if alignment_deadline is not None and now >= alignment_deadline:
          break
        if alignment_deadline is None and now >= deadline:
          active = ''
        set_key(active)
        if now < next_scan:
          time.sleep(min(.02,next_scan-now))
          continue
        scan_started = now
        next_scan = now+SCAN_INTERVAL
        motion_end = deadline if alignment_deadline is None else alignment_deadline
        frame,boxes,timing = scan(worker,active,motion_end)
        now = time.monotonic()
        if avoid_obstacles:
          if not landmark_scan_enabled and scan_started >= landmark_scan_at:
            landmark_scan_enabled = True
            log('landmark_scan_start',stage=stage,elapsed_seconds=round(scan_started-start,3))
          avoid_key,side,avoid_goal = pillar_command(boxes,side)
          if not avoid_key:
            set_key('')
            mark('pillar_avoidance',frame,boxes,None,'',timing)
            raise RuntimeError('기둥 회피 방향 확보 실패')
          if avoid_goal:
            # Obstacles take priority over a visible destination. Respect the
            # approach/alignment deadline even if the bypass is unfinished.
            if now >= motion_end:
              set_key('')
              mark('pillar_avoidance',frame,boxes,avoid_goal,'',timing)
              break
            active = avoid_key
            set_key(active)
            mark('pillar_avoidance',frame,boxes,avoid_goal,active,timing)
            log('pillar_steer',key=active,side=side,goal=avoid_goal[0])
            continue
          if not landmark_scan_enabled:
            active = key if now < deadline else ''
            set_key(active)
            mark('pillar_avoidance',frame,boxes,None,active,timing)
            continue
        goal = landmark_command(stage,boxes)
        if goal:
          if alignment_deadline is None:
            alignment_deadline = now+ALIGN_SECONDS
            log('landmark_detected',stage=stage,target=goal[0])
          misses = 0
          active = goal[1]
          if not active:
            set_key(continue_key)
            mark(stage,frame,boxes,goal,continue_key,timing)
            log('alignment_ready',stage=stage,method='yolo',target=goal[0])
            return True
        elif alignment_deadline is None:
          if now >= deadline:
            set_key('')
            mark(stage,frame,boxes,None,'',timing)
            break
          active = key
        else:
          active = ''
          misses += 1
        set_key(active)
        mark(stage,frame,boxes,goal,active,timing)
        if misses >= MAX_LOST_SCANS:
          break
    set_key('')
    if raise_on_failure:
      raise RuntimeError(stage+' 문양 정렬 실패')
    return False

  def bypass_first_diamond(deadline):
    active = 'd'
    seen = False
    misses = 0
    next_scan = time.monotonic()
    px,py = PLAYER_FOOT
    log('diamond_bypass_start')
    with ThreadPoolExecutor(max_workers=1) as worker:
      while time.monotonic() < deadline:
        keys.check()
        now = time.monotonic()
        set_key(active)
        if now < next_scan:
          time.sleep(min(.02,next_scan-now,deadline-now))
          continue
        next_scan = now+SCAN_INTERVAL
        frame,boxes,timing = scan(worker,active,deadline)
        if time.monotonic() >= deadline:
          break
        candidates = [b for b in boxes if int(b[5]) == EXT_NAMES.index('diamond_ornament')
                      and b[4] >= CONFIDENCE and b[2]-b[0] >= 24 and b[3]-b[1] >= 24]
        if len(candidates) == 1:
          seen = True
          misses = 0
          box = candidates[0]
          clear = box[1] >= py+DIAMOND_BYPASS_CLEARANCE
          active = 'd' if clear else 'wd'
          set_key(active)
          mark('diamond_bypass',frame,boxes,((center(box)[0],box[1]),'' if clear else 'wd',
               (0.,0.)),active,timing)
          if clear:
            log('diamond_bypass_ready',top=box[1],clearance=box[1]-py)
            return True
        else:
          if seen:
            active = ''
            misses += 1
          set_key(active)
          mark('diamond_bypass',frame,boxes,None,active,timing)
          if misses >= MAX_LOST_SCANS:
            break
    set_key('')
    log('diamond_bypass_failed',seen=seen)
    return False

  def avoid_pillars(seconds):
    log('pillar_drive_start',seconds=seconds,key='s')
    # Inspect the first frame before moving; afterward steer continuously.
    end = time.monotonic()+seconds
    next_scan = time.monotonic()
    side = active = ''
    with ThreadPoolExecutor(max_workers=1) as worker:
      while time.monotonic() < end:
        keys.check()
        now = time.monotonic()
        set_key(active)
        if now < next_scan:
          time.sleep(min(.02,next_scan-now,end-now))
          continue
        next_scan = now+SCAN_INTERVAL
        frame,boxes,timing = scan(worker,active,end)
        if time.monotonic() >= end:
          break
        active,side,goal = pillar_command(boxes,side)
        set_key(active)
        mark('pillar_avoidance',frame,boxes,goal,active,timing)
        log('pillar_steer',key=active or 'STOP',side=side,goal=goal[0] if goal else None)
        if not active:
          raise RuntimeError('기둥 회피 방향 확보 실패')
    set_key('')
    log('pillar_drive_end',arrival_verified=False,reason='pillar-only test; R04 arrival not checked')

  def map_fallback(map_target, retry_yolo):
    from waypoint_navigation import waypoint_position as nav_position
    set_key('')
    keys.check()
    overlay.show('MAP CHECK',map_target+' exact exit cells')
    full_map = cv2.imread(str(DUNGEON/'maps'/'merged_map.png'))
    if full_map is None:
      raise FileNotFoundError('merged_map.png')
    route = json.loads((DUNGEON/'maps'/'waypoint_map.json').read_text(encoding='utf-8'))
    grid = np.load(DUNGEON/'maps'/'map_grid.npy')
    size = route['cell_size_px']
    segment = next(s for s in route['segments'] if s['to'] == map_target)
    exits = [tuple(c) for c in segment['exit']]
    nav_position.MAP_REGION = MAP_REGION
    max_moves = 10 if map_target == 'R02' else 5
    if map_target == 'R02':
      from waypoint_navigation import waypoint_navigation as nav
      rows, cols = np.indices(grid.shape)
      allowed = np.zeros(grid.shape, dtype=bool)
      for ex,ey in exits:
        allowed |= abs(cols-ex)+abs(rows-ey) <= 5
      for row,left,right in segment.get('map_assist_rows', []):
        allowed[row,left:right+1] = True
      allowed &= grid == 0
      assist_grid = np.where(allowed, 0, 1)
      clearance = cv2.distanceTransform((grid == 0).astype(np.uint8), cv2.DIST_L2, 5)
    for attempt in range(max_moves+1):
      set_key('')
      keys.check()
      try:
        with overlay.hidden():
          position = nav_position.capture_position(full_map, str(run_dir/f'map_{map_target.lower()}_{attempt}.png'))
      except ValueError as exc:
        log('map_failed', target=map_target, error=str(exc))
        return False
      keys.check()
      arrived = map_arrived(position,route,map_target)
      log('map_arrival_candidate', target=map_target, position=position, arrival_verified=arrived)
      if arrived:
        return 'map_exact_exit_cells'
      if attempt == max_moves:
        break
      x,y = (int(p)//size for p in position)
      # Keep the original distance limit unless a room-specific assist row allows it.
      distance = min(abs(x-ex)+abs(y-ey) for ex,ey in exits)
      extended = any(row == y and left <= x <= right
                     for row,left,right in segment.get('map_assist_rows', []))
      if (distance > 5 and not extended) or not (0 <= y < grid.shape[0] and 0 <= x < grid.shape[1]):
        break
      if map_target == 'R02':
        if grid[y,x] != 0:
          try:
            x,y = nav.nearest_open(assist_grid, position)
          except RuntimeError as exc:
            log('map_assist_failed', target=map_target, position=position, reason=str(exc))
            break
          log('map_assist_snap', target=map_target, position=position, cell=(x,y))
        path = nav.grid_search(grid, clearance, (x,y), exits, allowed=allowed)
        if not path or len(path) < 2:
          log('map_assist_failed', target=map_target, position=position, reason='no movement path')
          break
        nx,ny = path[1]
        key = nav.DIRECTIONS[(nx-x,ny-y)]
      else:
        if grid[y,x] != 0:
          break
        options = []
        for key,dx,dy in (('s',0,1),('w',0,-1),('d',1,0),('a',-1,0)):
          nx,ny = x+dx,y+dy
          if not (0 <= ny < grid.shape[0] and 0 <= nx < grid.shape[1]) or grid[ny,nx] != 0:
            continue
          remaining = min(abs(nx-ex)+abs(ny-ey) for ex,ey in exits)
          if remaining < distance:
            options.append((remaining,key))
        if not options:
          break
        _,key = min(options,key=lambda item:item[0])
      move_seconds = 0.3 if map_target == 'R03' else 1.0
      log('map_assist', target=map_target, attempt=attempt+1, position=position, key=key, seconds=move_seconds)
      hold(key,move_seconds,map_target+' map assist')
      set_key('')
      if retry_yolo():
        return 'yolo'
    return False

  try:
    route = ['R01','J01','R02','R03','R04']
    route = ['R03','R04'] if target == 'pillar_test' else route[:route.index(target)+1]
    log('start',route=route,model=str(ext_path if target == 'pillar_test' else model_path))
    if not auto_start:
      print(('R03' if target == 'pillar_test' else 'R01')+'에서 게임 창을 활성화하고 F8을 누르세요. F12로 취소합니다.')
      recorder.wait_for_start(keys)
    elif hwnd is None:
      print('5초 안에 게임 창을 활성화하세요. F12 중단.')
      time.sleep(5)
      keys.check()
    log('capture_backend', **capture_session.start())
    with recorder.timer_resolution():
      if target == 'pillar_test':
        use_extension('r03_r04')
        avoid_pillars(south_seconds)
        log('complete',target='R04_approach_test',arrival_verified=False)
        return True
      if not align('lane_stripe',confirmations=2):
        raise RuntimeError('R01 세 줄 사이 진입 실패')
      scan_at = hold('s',JUNCTION_SCAN_AFTER,'R01 -> J01')
      junction_deadline = scan_at+S_TO_JUNCTION-JUNCTION_SCAN_AFTER
      if align('junction_right',initial_key='s',confirmations=2,approach_deadline=junction_deadline):
        method = 'yolo'
      else:
        method = map_fallback('J01',lambda: align('junction_right',confirmations=2))
        if not method:
          raise RuntimeError('J01 교차로 도착 판정 실패')
      log('waypoint_ready',target='J01',method=method,arrival_verified=True)
      if target == 'J01':
        hold('d',D_AFTER_JUNCTION,'J01 -> east test')
        set_key('')
        log('complete',target='J01',east_seconds=D_AFTER_JUNCTION)
        return True
      use_extension('j01_r02')
      diamond_deadline = time.monotonic()+D_TO_DIAMOND
      hold('d',FIRST_DIAMOND_SCAN_AFTER,'J01 -> first diamond initial')
      bypassed = bypass_first_diamond(diamond_deadline)
      remaining = diamond_deadline-time.monotonic()
      if bypassed and remaining >= DIAMOND_SCAN_AFTER and drive_to_landmark(
          'diamond_ornament','d',remaining,DIAMOND_SCAN_AFTER,
          '' if target == 'R02' else 'd',raise_on_failure=False):
        method = 'yolo'
      else:
        method = map_fallback('R02',lambda: drive_to_landmark(
          'diamond_ornament','',BLIND_SCAN_SECONDS,0,raise_on_failure=False))
        if not method:
          raise RuntimeError('R02 문양 정렬 및 지도 보조 도착 판정 실패')
      log('waypoint_ready',target='R02',method=method,arrival_verified=True,transit=target != 'R02')
      if target == 'R02':
        log('complete',target='R02',arrival_verified=True)
        return True
      use_extension('r02_r03')
      hold('d',D_AFTER_DIAMOND,'R02 -> curve')
      curve()
      if drive_to_landmark('left_corner_triangle','s',S_TO_CORNER,CORNER_SCAN_AFTER,
                           raise_on_failure=False):
        method = 'yolo'
      else:
        method = map_fallback('R03',lambda: drive_to_landmark(
          'left_corner_triangle','',BLIND_SCAN_SECONDS,0,raise_on_failure=False))
        if not method:
          raise RuntimeError('R03 문양 정렬 및 지도 보조 도착 판정 실패')
      
      hold('a',R03_A_AFTER_ALIGN,'R03 left move after right alignment')
      set_key('')
      log('waypoint_ready',target='R03',method=method,arrival_verified=True)
      if target == 'R03':
        log('complete',target='R03',arrival_verified=True)
        return True
      use_extension('r03_r04')
      if drive_to_landmark('large_ornament','s',S_TO_R04,R04_SCAN_AFTER,
                           avoid_obstacles=True,raise_on_failure=False):
        method = 'yolo'
      else:
        method = map_fallback('R04',lambda: drive_to_landmark(
          'large_ornament','',BLIND_SCAN_SECONDS,0,avoid_obstacles=True,raise_on_failure=False))
        if not method:
          raise RuntimeError('R04 문양 정렬 및 지도 보조 도착 판정 실패')
      log('waypoint_ready',target='R04',method=method,arrival_verified=True)
      log('complete',target='R04',arrival_verified=True)
      return True
  except Exception as exc:
    log('stopped',error=str(exc),traceback=traceback.format_exc())
    return False
  finally:
    try:
      if serial_used:
        set_key('',force=True)
    finally:
      try:
        overlay.close()
      finally:
        try:
          capture_session.close()
        finally:
          if serial_used:
            close_serial()


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument('--device',default='0')
  parser.add_argument('--weights')
  parser.add_argument('--no-overlay',action='store_true')
  parser.add_argument('--target',choices=('J01','R02','R03','R04','pillar_test'),default='R04')
  parser.add_argument('--extension-weights')
  parser.add_argument('--south-seconds',type=float,default=0.,
                      help='pillar_test 전용 R03 이후 남쪽 기둥 회피 시간 (R04 도착 판정 아님)')
  args = parser.parse_args()
  return run(device=args.device,weights=args.weights,show_overlay=not args.no_overlay,
             target=args.target,extension_weights=args.extension_weights,south_seconds=args.south_seconds)


if __name__ == '__main__':
  raise SystemExit(0 if main() else 1)
