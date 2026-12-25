"""Dungeon 02 first test route: lane -> triangle -> J01 -> east 5 seconds."""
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

# Normal movement settings; all times in seconds, screen coordinates at 1280x720.
S_TO_TRIANGLE = 2.0
S_TO_JUNCTION = 3.0
D_AFTER_JUNCTION = 5.0
CONFIDENCE = .40
LANE_EDGE_MARGIN = 20  # Pixels inside each stripe's inner edge.
LANE_SINGLE_RATIO = .30
LANE_PAIR_GRACE = .40
LANE_SEARCH_SECONDS = 2.5
TRIANGLE_CENTER_RATIO = .40
JUNCTION_CENTER_RATIO = .10
PLAYER_FOOT = (640, 415)
SCAN_INTERVAL = .20
MAX_SCAN_SECONDS = 1.5
BLIND_SCAN_SECONDS = 2.0
ALIGN_SECONDS = 8.0
MAX_LOST_SCANS = 3
HEARTBEAT = .4
IMGSZ = 512
NAMES = ('lane_stripe', 'triangle', 'junction_right')
MASKS = {'': 0, 'w': 1, 'a': 2, 's': 4, 'd': 8}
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


def map_arrived(position, route):
  segment = next(s for s in route['segments'] if s['from'] == 'R01' and s['to'] == 'J01')
  x, y = position
  cell = [int(x)//route['cell_size_px'], int(y)//route['cell_size_px']]
  return segment['map_arrival'] == 'exact_exit_cells' and cell in segment['exit']


def run(device=0, weights=None, auto_start=False, show_overlay=True):
  import cv2
  import numpy as np
  import pyautogui
  from serial_comm import send_and_wait, close_serial
  from waypoint_navigation import c01_route as recorder
  from waypoint_navigation.debug_overlay import Overlay
  from waypoint_navigation.settings import GAME_REGION, MAP_REGION
  from yolo_navigation.model_cache import load_model
  from yolo_navigation.scan_timing import predict, scan_times

  model_path = Path(weights) if weights else WEIGHTS
  model = load_model(model_path, device)
  if tuple(model.names[i] for i in range(len(model.names))) != NAMES:
    raise ValueError(f'잘못된 YOLO 클래스: {model.names}')
  debug_run = ROOT / 'debug' / DUNGEON.name / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
  run_dir = debug_run / 'r01_j01'
  run_dir.mkdir(parents=True)
  keys = recorder.WindowsKeys()
  overlay = Overlay(GAME_REGION, enabled=show_overlay)
  mask, last_send, serial_used, seq = 0, 0., False, 0
  lane_search_seconds = 0.

  def log(event, **data):
    info = dict(event=event, time=datetime.now().isoformat(timespec='milliseconds'),
                dungeon_id=DUNGEON.name, debug_segment=run_dir.name, **data)
    print(info, flush=True)
    with (debug_run/'result.jsonl').open('a', encoding='utf-8') as f:
      f.write(json.dumps(info, ensure_ascii=False)+'\n')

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

  def observe():
    started = time.monotonic()
    with overlay.hidden():
      image = pyautogui.screenshot(region=GAME_REGION)
    frame = cv2.resize(cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR), (1280, 720),
                       interpolation=cv2.INTER_AREA)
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
      label = f'{NAMES[cls]} {box[4]:.0%}'
      color = COLORS[cls]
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
      cv2.drawMarker(drawn,(x,y),(255,0,255),cv2.MARKER_CROSS,24,2)
      marks.append({'rect':[x-8,y-8,x+8,y+8],'label':'TARGET','color':'#ff00ff'})
    mode = f' | {lane_mode}' if lane_mode else ''
    overlay.show(stage, f'{active.upper() or "STOP"} | {timing["total_ms"]:.0f}ms{mode}', marks)
    cv2.imwrite(str(run_dir/f'{seq:04d}_raw.jpg'),frame)
    cv2.imwrite(str(run_dir/f'{seq:04d}_overlay.jpg'),drawn)
    log('floor_scan', frame=seq, stage=stage, detections=boxes,
        target=target[0] if target else None, tolerance=target[2] if target else None,
        key=active or 'STOP', status='centered' if target and not target[1] else
        'tracking' if target else 'not found', **({'lane_mode':lane_mode} if lane_mode else {}))

  def align(stage, initial_key='', confirmations=1, continue_key=None):
    nonlocal lane_search_seconds
    start = next_scan = time.monotonic()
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
        while time.monotonic()-start < ALIGN_SECONDS:
          keys.check()
          now = time.monotonic()
          move_deadline = pair_hold_until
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
          if now < next_scan:
            time.sleep(min(.02,next_scan-now))
            continue
          next_scan = now+SCAN_INTERVAL
          frame, boxes, timing = scan(worker,active,move_deadline)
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
            if not seen and time.monotonic()-start >= BLIND_SCAN_SECONDS:
              active = ''
              set_key(active)
              mark(stage,frame,boxes,None,active,timing)
              return False
            set_key(active)
            mark(stage,frame,boxes,None,active,timing)
            if seen and misses >= MAX_LOST_SCANS:
              return False
        return False
      finally:
        finish_single_search()
        if not completed or not continue_key:
          set_key('')

  def map_fallback():
    from waypoint_navigation import waypoint_position as nav_position
    set_key('')
    keys.check()
    overlay.show('MAP CHECK','J01 exact exit cells')
    full_map = cv2.imread(str(DUNGEON/'maps'/'merged_map.png'))
    if full_map is None:
      raise FileNotFoundError('merged_map.png')
    route = json.loads((DUNGEON/'maps'/'waypoint_map.json').read_text(encoding='utf-8'))
    nav_position.MAP_REGION = MAP_REGION
    try:
      with overlay.hidden():
        position = nav_position.capture_position(full_map, str(run_dir/'map_j01.png'))
    except ValueError as exc:
      log('map_failed', error=str(exc))
      return False
    keys.check()
    arrived = map_arrived(position,route)
    log('map_arrival_candidate', target='J01', position=position, arrival_verified=arrived)
    return arrived

  try:
    log('start', route=['R01','J01'], model=str(model_path))
    if not auto_start:
      print('R01에서 게임 창을 활성화하고 F8을 누르세요. F12로 취소합니다.')
      recorder.wait_for_start(keys)
    with recorder.timer_resolution():
      if not align('lane_stripe',confirmations=2,continue_key='s'):
        raise RuntimeError('R01 세 줄 사이 진입 실패')
      hold('s',max(0., S_TO_TRIANGLE-lane_search_seconds),'R01 -> triangle')
      if not align('triangle',initial_key='s',continue_key='s'):
        raise RuntimeError('삼각형 문양 정렬 실패')
      hold('s',S_TO_JUNCTION,'triangle -> J01')
      if align('junction_right',initial_key='s',confirmations=2):
        method = 'yolo'
      elif map_fallback():
        method = 'map_exact_exit_cells'
      else:
        raise RuntimeError('J01 교차로 도착 판정 실패')
      log('waypoint_ready',target='J01',method=method,arrival_verified=True)
      hold('d',D_AFTER_JUNCTION,'J01 -> east test')
      set_key('')
      log('complete',target='J01',east_seconds=D_AFTER_JUNCTION)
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
        if serial_used:
          close_serial()


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument('--device',default='0')
  parser.add_argument('--weights')
  parser.add_argument('--no-overlay',action='store_true')
  args = parser.parse_args()
  return run(device=args.device,weights=args.weights,show_overlay=not args.no_overlay)


if __name__ == '__main__':
  raise SystemExit(0 if main() else 1)
