# -*- coding: utf-8 -*-
"""R01 -> J01: YOLO stair/pillar entry, continuous corridor travel and J01 floor alignment."""
import argparse
from debug_cleanup import new_debug_run
import json
import math
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
PLAYER_FOOT = (640, 415)
FORWARD_AXIS = (.46, -1.)
RIGHT_AXIS = (1., .48)
SCAN_INTERVAL = .2
HEARTBEAT = .4
MAX_SCAN_SECONDS = 1.5
MAX_SECONDS = 90
VISUAL_STALL_SECONDS = 1.5
MAX_AVOID_RECOVERIES = 4
OBSTACLE_SEARCH_SECONDS = 4.0
LEFT_ROCK_CONFIDENCE = .50
LEFT_ROCK_SEARCH_SECONDS = 4.0
LEFT_ROCK_FRONT_FORWARD = 1.8
LEFT_ROCK_FRONT_RIGHT = .25
LEFT_ROCK_ARRIVAL_PX = 40.0
MAP_RETRIES = 2
CORRIDOR_MAP_SECONDS = 7
NEAR_MAP_SECONDS = 3.0
FLOOR_CONFIRM_RADIUS = 24.0
MAX_FLOOR_MOVES = 40
MAX_FLOOR_RECOVERIES = 3
FLOOR_CENTER_SCANS = 2
J01_FLOOR_SCAN_DELAY_SECONDS = 4.0
FLOOR_CENTER_RATIO = .22
J01_CENTER_RATIO = .40
J01_MAP_ARRIVAL_RADIUS = 5.0
CORRIDOR_PATTERN = (('w', .25), ('wd', .28))
MAX_LOST_SCANS = 5
MAX_BLIND_MOVES = 12
BLIND_STEP_MS = 800
MAX_BLIND_STAGNANT = 3
MAX_CORRECTIONS = 5
ENTRY_PROGRESS_MARGIN = 3
MIN_PAIR_SPAN = 55
MAX_PAIR_SPAN = 650
PAIR_DEPTH_RATIO = .25
GATE_LATERAL_RATIO = .15
MASKS = {'': 0, 'w': 1, 'a': 2, 'd': 8, 'wa': 3, 'wd': 9,
         's': 4, 'sa': 6, 'sd': 12}


def project(point, origin=PLAYER_FOOT):
  """Convert game-screen coordinates to the existing W/D axes."""
  dx, dy = point[0] - origin[0], point[1] - origin[1]
  fx, fy = FORWARD_AXIS
  rx, ry = RIGHT_AXIS
  det = fx * ry - fy * rx
  forward = (dx * ry - dy * rx) / det
  lateral = (fx * dy - fy * dx) / det
  return forward, lateral


def center(box):
  return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def base_point(box):
  return ((box[0] + box[2]) / 2, box[3])


def choose_stair(boxes, previous=None):
  candidates = []
  for box in boxes:
    point = center(box)
    forward, lateral = project(point)
    if forward < -35:
      continue
    score = abs(lateral) + .18 * max(0, forward) - 20 * box[4]
    if previous is not None:
      score += .45 * abs(project(point, previous)[1])
    candidates.append((score, point, box))
  return min(candidates, key=lambda item: item[0]) if candidates else None


def choose_gate(pillars, stair=None, previous=None):
  """Pair bases along the D axis; reject pillars at different depths."""
  candidates = []
  for i, first in enumerate(pillars):
    for second in pillars[i + 1:]:
      left, right = sorted((first, second), key=lambda box: project(base_point(box))[1])
      lp, rp = base_point(left), base_point(right)
      depth, span = project(rp, lp)
      if not MIN_PAIR_SPAN <= span <= MAX_PAIR_SPAN:
        continue
      if abs(depth) > span * PAIR_DEPTH_RATIO:
        continue
      target = ((lp[0] + rp[0]) / 2, (lp[1] + rp[1]) / 2)
      forward, lateral = project(target)
      if forward < -80:
        continue
      # A detected stair provides an independent centreline reference.
      score = abs(depth) + .15 * abs(lateral) - 12 * (left[4] + right[4])
      if stair is not None:
        stair_depth, stair_lateral = project(target, stair)
        if abs(stair_lateral) > max(70, span * .55) or stair_depth < -80:
          continue
        score += abs(stair_lateral) * .8
      if previous is not None:
        jump = math.dist(target, previous)
        if jump > 155:
          continue
        score += jump * .5
      candidates.append((score, target, span, left, right))
  if not candidates:
    return None
  candidates.sort(key=lambda item: item[0])
  # Without a stair or tracked gate, do not guess among multiple pairs.
  if stair is None and previous is None and len(candidates) > 1:
    return None
  return candidates[0]


def choose_left_rock(boxes, mask):
  # Use the learned physical landmark, not the leftmost screen object.
  candidates = [b for b in boxes if b.get('class_id') == 1 and
                b.get('confidence', 0.) >= LEFT_ROCK_CONFIDENCE]
  if len(candidates) != 1 or mask is None:
    return None
  x1, y1, x2, y2 = candidates[0]['rect']
  h, w = mask.shape
  width = x2 - x1
  if width < 24 or x1 <= 2 or y1 <= 2 or x2 >= w-3 or y2 >= h-3:
    return None
  # Scale the ground target with the rock width to follow automatic zoom.
  point = ((x1 + x2) / 2 + width * (-LEFT_ROCK_FRONT_FORWARD * FORWARD_AXIS[0] + LEFT_ROCK_FRONT_RIGHT * RIGHT_AXIS[0]),
           y2 + width * (-LEFT_ROCK_FRONT_FORWARD * FORWARD_AXIS[1] + LEFT_ROCK_FRONT_RIGHT * RIGHT_AXIS[1]))
  x, y = map(round, point)
  if not (0 <= x < w and 0 <= y < h) or mask[y, x]:
    return None
  return point


def steering(target, span=None):
  forward, lateral = project(target)
  tolerance = max(20, span * GATE_LATERAL_RATIO) if span is not None else 35
  turn = 'd' if lateral > tolerance else 'a' if lateral < -tolerance else ''
  if (forward <= 0 if span is not None else forward < -25):
    return (turn if span is not None else ''), forward, lateral
  # Near the gate, correct sideways before going through it.
  if turn and forward < 25:
    return turn, forward, lateral
  return 'w' + turn, forward, lateral


def validate_start(nav, grid, position, room_cells):
  if nav.nearest_open(grid, position) not in room_cells:
    raise RuntimeError(f'R01 시작 방 밖: {position}')


def map_approach_command(nav, grid, clearance, edge, position, area, speed, blocked_key=None):
  # The map provides direction only; YOLO handles precise alignment.
  goal = edge['path'][edge['entry_index']]
  start = nav.nearest_open(grid, position)
  index, offset = nav.progress(edge['path'], position)
  if start == goal or (index >= edge['entry_index'] and offset <= 12):
    if not blocked_key:
      return edge['key'], BLIND_STEP_MS, goal
    goal = edge['path'][min(len(edge['path'])-1, max(index, edge['entry_index'])+3)]
  # Prefer the direction of the entrance itself, if the first grid cells
  # are walkable. Keep the existing planner for an obstructed diagonal.
  tx, ty = nav.to_pixel(goal)
  dx, dy = tx - position[0], ty - position[1]
  if not blocked_key and abs(dx) >= 3 and abs(dy) >= 3:
    sx, sy = (1 if dx > 0 else -1), (1 if dy > 0 else -1)
    x, y = start
    cells = ((x+sx, y), (x, y+sy), (x+sx, y+sy))
    if all(nav.is_open(grid, (cx, cy)) and area[cy, cx] for cx, cy in cells):
      return ('w' if sy < 0 else 's') + ('d' if sx > 0 else 'a'), BLIND_STEP_MS, goal
  blocked = set()
  if blocked_key and len(blocked_key) == 1:
    bx, by = nav.direction_for(blocked_key)
    blocked.add((start, (start[0]+bx, start[1]+by)))
  key, _, _, path = nav.local_command(grid, clearance, position, {goal}, area, speed, blocked)
  if blocked_key and key == blocked_key:
    raise RuntimeError('정체 방향을 제외한 지도 보조 경로 없음')
  if path is not None and any(not area[y, x] for x, y in path):
    raise RuntimeError('통로 입구 보조 경로가 허용 구역을 벗어남')
  return key, BLIND_STEP_MS, goal


def choose_floor(boxes, previous=None):
  candidates = []
  for box in boxes:
    x1, y1, x2, y2 = box[:4]
    if x2 <= x1 or y2 <= y1:
      continue
    point = center(box)
    f, l = project(point)
    jump = math.dist(point, previous) if previous is not None else 0.
    if previous is not None and jump > 180:
      continue
    candidates.append((abs(l) + .35 * abs(f) + .6 * jump - 20 * box[4], box))
  return min(candidates, key=lambda item: item[0])[1] if candidates else None


def floor_command(box, ratio=FLOOR_CENTER_RATIO):
  point = center(box)
  f, l = project(point)
  width, height = box[2] - box[0], box[3] - box[1]

  dx = (point[0] - PLAYER_FOOT[0]) / (width * ratio)
  dy = (point[1] - PLAYER_FOOT[1]) / (height * ratio)
  if dx * dx + dy * dy <= 1.:
    return '', 0, f, l
  tolerance = max(10., min(22., width * .06))
  key = ('w' if f > tolerance else 's' if f < -tolerance else '')
  key += ('d' if l > tolerance else 'a' if l < -tolerance else '')
  if not key:
    key = ('w' if f > 0 else 's') if abs(f) >= abs(l) else ('d' if l > 0 else 'a')
  ms = 120 if max(abs(f), abs(l)) < 50 else 200 if max(abs(f), abs(l)) < 120 else 300
  return key, ms, f, l


def approach_intent(target, desired, has_obstacle, map_hint, blind_active,
                    recovery_window=False, recovering=False):
  # The map supplies a heading; a visible obstacle can take over without
  # waiting for the staircase or a valid pillar pair.
  if recovering:
    return 'MAP', map_hint
  if recovery_window:
    return 'STOP', ''
  if desired:
    return 'TARGET', desired
  if target is None and has_obstacle and map_hint:
    return 'OBSTACLE', map_hint
  if target is None and blind_active:
    return 'MAP', map_hint
  return 'STOP', ''


def validate_map_position(nav, grid, edge, area, room_cells, position, previous=None, max_jump=150):
  if previous is not None and nav.distance(previous, position) > max_jump:
    raise ValueError(f'비정상 지도 위치 변화: {previous} -> {position}')
  try:
    snap = nav.nearest_open(grid, position)
  except RuntimeError as exc:
    if not str(exc).startswith('현재 위치 주변 이동 가능 격자 없음'):
      raise
    raise ValueError(str(exc)) from exc
  idx, offset = nav.progress(edge['path'], position)
  if not (area[snap[1], snap[0]] or snap in room_cells):
    raise ValueError(f'R01-J01 이동 구역 이탈: {position}')
  return position, idx, offset


def retry_map_position(capture, validate, on_retry, check):
  # Retry only coordinate recognition and validation failures.
  for attempt in range(MAP_RETRIES + 1):
    check()
    try:
      position = capture()
    except ValueError as exc:
      if attempt == MAP_RETRIES:
        raise
      on_retry(attempt + 1, str(exc))
      continue
    check()
    try:
      return validate(position)
    except ValueError as exc:
      if attempt == MAP_RETRIES:
        raise
      on_retry(attempt + 1, str(exc))


def corridor_slot(elapsed):
  t = elapsed % sum(seconds for _, seconds in CORRIDOR_PATTERN)
  for key, seconds in CORRIDOR_PATTERN:
    if t < seconds:
      return key, seconds - t
    t -= seconds
  return 'w', CORRIDOR_PATTERN[0][1]


def near_j01(nav, edge, position, index, offset, marker):
  return (index >= edge['exit_index'] - 8 and offset <= 15 and
          nav.distance(position, marker) <= FLOOR_CONFIRM_RADIUS)


def box_mark(point, label, color):
  x, y = map(round, point)
  return {'rect': [max(0, x-4), max(0, y-4), min(1279, x+4), min(719, y+4)],
          'label': label, 'color': color}


def run(preview=False, device=0, shared_floor=None, keep_serial=False,
        auto_start=False, show_overlay=True, debug_run=None, capture_session=None):
  import cv2
  from yolo_navigation.model_cache import load_model
  from yolo_navigation.scan_timing import predict, scan_times
  from waypoint_navigation import c01_route as recorder
  from . import junction_arrival as junction
  from waypoint_navigation import waypoint_navigation as nav
  from waypoint_navigation.debug_overlay import Overlay
  from waypoint_navigation.game_capture import YoloCapture
  from waypoint_navigation.settings import GAME_REGION, MAP_REGION
  from .yolo_pillar_live_test import MODEL_PATH as PILLAR_PATH, suppress_duplicates
  from .yolo_corridor_v5_live_test import MODEL_PATH as STAIR_PATH
  from .yolo_live_test import MODEL_PATH as FLOOR_PATH
  from .obstacle_avoidance import MODEL_PATH as OBSTACLE_PATH, LOOKAHEAD, detect_obstacles, avoid

  if not preview:
    from serial_comm import send_and_wait, close_serial
  paths = (PILLAR_PATH, STAIR_PATH, OBSTACLE_PATH)
  if shared_floor is None:
    paths += (FLOOR_PATH,)
  for path in paths:
    if not path.is_file():
      raise FileNotFoundError(path)
  pillar_model, stair_model, obstacle_model = (load_model(p, device) for p in paths[:3])
  if obstacle_model.task != "segment":
    raise ValueError("obstacle_v1은 segmentation 모델이어야 합니다.")
  if shared_floor is None:
    floor_model = load_model(FLOOR_PATH, device)
  else:
    FLOOR_PATH, floor_model = shared_floor

  if not preview:
    full_map, _, grid, clearance, nodes, _ = nav.load_cached_data()
    edge = nodes['R01']['segments']['J01']
    area = nav.path_area(grid, edge['path'], 6)
    for x, y in nodes['R01']['start_cells']:
      area[y, x] = True
    goals = junction.goals(nav, grid, edge)
    # The map is used only to identify the vicinity of J01, not its center.
    marker = junction.point(nodes['J01']['pixel'])
    speed = {key: nav.INITIAL_SPEED for key in nav.MOVE_DIRECTIONS.values()}
    nav.position.MAP_REGION = MAP_REGION

  debug_run = debug_run or new_debug_run()
  run_dir = debug_run / 'r01_j01'
  run_dir.mkdir(exist_ok=True)
  keys = recorder.WindowsKeys()
  overlay = Overlay(GAME_REGION, enabled=show_overlay)
  own_capture = capture_session is None
  if own_capture:
    capture_session = YoloCapture(GAME_REGION)
  mask, last_send, serial_used = 0, 0., False
  seq = 0
  obstacle_mask, obstacle_boxes = None, []

  def log(event, **data):
    info = dict(event=event, time=datetime.now().isoformat(timespec='milliseconds'), **data)
    info.update(dungeon_id=debug_run.parent.name, debug_segment=run_dir.name)
    print(info)
    with (debug_run / 'result.jsonl').open('a', encoding='utf-8') as f:
      f.write(json.dumps(info, ensure_ascii=False) + '\n')

  def set_key(key='', force=False):
    nonlocal mask, last_send, serial_used
    if preview:
      return
    value = MASKS[key]
    if force or value != mask or (value and time.monotonic() - last_send >= HEARTBEAT):
      serial_used = True
      send_and_wait(f'16!{value}', timeout=.75)
      if value != mask:
        log('key', key=key or 'STOP', mask=value)
      mask, last_send = value, time.monotonic()

  def wait(seconds, key=''):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
      keys.check()
      set_key(key)
      time.sleep(min(.03, max(0., end - time.monotonic())))

  def map_position(previous=None, max_jump=150):
    set_key('')
    keys.check()
    overlay.show('MAP CHECK', 'R01 -> J01')

    def capture():
      with overlay.hidden():
        return nav.position.capture_position(full_map, str(run_dir / f'map_{time.time_ns()}.png'))

    def validate(position):
      return validate_map_position(nav, grid, edge, area, nodes['R01']['start_cells'],
                                   position, previous, max_jump)

    def on_retry(attempt, error):
      log('map_retry', attempt=attempt, max_retries=MAP_RETRIES, error=error)
      overlay.show('MAP RETRY', f'{attempt}/{MAP_RETRIES}')

    position, idx, offset = retry_map_position(capture, validate, on_retry, keys.check)
    log('map', position=position, index=idx, offset=round(offset, 1))
    return position, idx, offset

  def detect(model, frame, timing):
    result = predict(model, timing, source=frame, imgsz=512, conf=.25, device=device, verbose=False)
    return suppress_duplicates(result.boxes.data.cpu().tolist())

  def observe(mode="approach"):
    nonlocal seq, obstacle_mask, obstacle_boxes
    keys.check()
    started = time.monotonic()
    frame = capture_session.grab(overlay)
    captured = time.monotonic()
    timing = {}
    stairs, pillars = (detect(stair_model, frame, timing), detect(pillar_model, frame, timing)) if mode == "approach" else ([], [])
    floors = detect(floor_model, frame, timing) if mode == "floor" or preview else []
    obstacle_mask, obstacle_boxes = detect_obstacles(obstacle_model, frame, device, timing=timing) if mode == "approach" else (None, [])
    keys.check()
    finished = time.monotonic()
    elapsed = finished - started
    if elapsed > MAX_SCAN_SECONDS and not preview:
      set_key('')
      log('yolo_timing', frame=seq+1, mode=mode, **scan_times(started, captured, finished, timing))
      raise RuntimeError(f'YOLO 스캔 지연: {elapsed:.2f}s')
    seq += 1
    log('yolo_timing', frame=seq, mode=mode, **scan_times(started, captured, finished, timing))
    return frame, stairs, pillars, floors, elapsed

  def show(frame, stairs, pillars, target, kind, key, gate, elapsed, floors=()):
    boxes = list(obstacle_boxes)
    for name, detections, color in (('STAIR', stairs, '#50bfff'), ('PILLAR', pillars, '#50e58a'), ('FLOOR', floors, '#60cfff')):
      for b in detections:
        boxes.append({'rect': list(map(round, b[:4])), 'label': f'{name} {b[4]:.0%}', 'color': color})
        if name == 'PILLAR':
          p = base_point(b)
          boxes.append(box_mark(p, f'BASE {tuple(map(round, p))}', '#ffcf48'))
    if gate is not None:
      for b in gate[3:5]:
        boxes.append({'rect': list(map(round, b[:4])), 'label': 'SELECTED', 'color': '#ffcf48'})
    if target is not None:
      boxes.append(box_mark(target, f'{kind} TARGET', '#ff80d0'))
    boxes.append(box_mark(PLAYER_FOOT, 'PLAYER', '#ffffff'))
    title = 'PREVIEW' if preview else 'R01 -> J01'
    overlay.show(title, f'{kind} | {key.upper() or "STOP"} | {elapsed*1000:.0f}ms', boxes)
    if show_overlay and overlay.proc is None:
      raise RuntimeError('디버그 오버레이 중단')
    if seq % 5 == 1 or not key:
      cv2.imwrite(str(run_dir / f'{seq:04d}_raw.jpg'), frame)
      if obstacle_mask is not None and obstacle_mask.any():
        marked = frame.copy()
        marked[obstacle_mask > 0] = (40, 60, 255)
        cv2.imwrite(str(run_dir / f'{seq:04d}_obstacle.jpg'), cv2.addWeighted(frame, .65, marked, .35, 0))

  def save_floor_candidate(frame, floors, selected):
    cv2.imwrite(str(run_dir / f'{seq:04d}_floor_candidate.jpg'), frame)
    marked = frame.copy()
    for box in floors:
      l,t,r,b = map(round,box[:4])
      chosen = box is selected
      color = (80,229,80) if chosen else (255,207,96)
      label = f'{"SELECTED " if chosen else ""}FLOOR {box[4]:.0%}'
      cv2.rectangle(marked,(l,t),(r,b),color,2)
      origin = (max(0,l),max(18,t-5))
      cv2.putText(marked,label,origin,cv2.FONT_HERSHEY_SIMPLEX,.6,(0,0,0),3)
      cv2.putText(marked,label,origin,cv2.FONT_HERSHEY_SIMPLEX,.6,color,1)
    cv2.imwrite(str(run_dir / f'{seq:04d}_floor_candidate_match.jpg'), marked)

  def entered(index, offset):
    return index >= edge['entry_index'] + ENTRY_PROGRESS_MARGIN and offset <= 12

  try:
    if show_overlay and overlay.proc is None:
      raise RuntimeError('디버그 오버레이 시작 실패')
    if preview:
      print('인식 및 방향 미리보기(입력 없음). F12 종료.')
    else:
      print('R01 방 내부에서 시작. 북쪽 고정, 기존 줌, 자동 사냥/탑승 해제, 지도 닫기.')
      if auto_start:
        print('R01 -> J01 자동 이동 시작. F12 중단.')
        keys.check()
      else:
        print('게임 창 활성화 후 F8 시작, F12 중단. 다른 시리얼 사용 프로그램은 종료하세요.')
        overlay.show('READY', 'R01 room | F8 start | F12 stop')
        recorder.wait_for_start(keys)
      if not capture_session.started:
        log('capture_backend', **capture_session.start())
      set_key('', force=True)
      pos, index, offset = map_position()
      validate_start(nav, grid, pos, nodes['R01']['start_cells'])
    log('floor_model', path=str(FLOOR_PATH), shared=shared_floor is not None)
    log('obstacle_model', path=str(OBSTACLE_PATH))
    started = time.monotonic()
    previous_gate = previous_stair = None
    gate_count = lost = 0
    blind_moves = blind_stagnant = 0
    blind_until = None
    blind_key = ''
    blind_start = None
    map_dirty = False
    visual_anchor = None
    visual_mode = None
    visual_progress = started
    obstacle_search_started = None
    rock_started = None
    rock_done = False
    phase = 'APPROACH'
    corridor_map_verified = True
    recovery_key = None
    recoveries = 0
    last_motion_key = ''
    while phase == 'APPROACH':
      keys.check()
      if not preview and time.monotonic() - started > MAX_SECONDS:
        raise RuntimeError('이동 최대 시간 초과')
      cycle = time.monotonic()
      if blind_until is not None and cycle >= blind_until:
        set_key('')
      frame, stairs, pillars, floors, elapsed = observe()
      stair = choose_stair(stairs, previous_stair)
      stair_point = stair[1] if stair else None
      previous_stair = stair_point
      gate = choose_gate(pillars, stair_point, previous_gate)
      if gate:
        gate_count = gate_count + 1 if previous_gate is not None else 1
        previous_gate = gate[1]
      else:
        gate_count, previous_gate = 0, None
      target, span, kind = None, None, 'NO TARGET'
      if gate and gate_count >= 2:
        target, span, kind = gate[1], gate[2], 'PILLAR GATE'
      elif stair_point is not None:
        target, kind = stair_point, 'STAIR'
      now = time.monotonic()
      if rock_started is not None and not rock_done:
        if target is not None or gate is not None:
          rock_done = True
          log('left_rock_end', reason='entrance_visible', frame=seq)
        elif now - rock_started >= LEFT_ROCK_SEARCH_SECONDS:
          rock_done = True
          log('left_rock_end', reason='search_timeout', frame=seq)
      if target is None and gate is None and not rock_done:
        rock_point = choose_left_rock(obstacle_boxes, obstacle_mask)
        if rock_point is not None:
          rock_forward, _ = project(rock_point)
          if math.dist(rock_point, PLAYER_FOOT) <= LEFT_ROCK_ARRIVAL_PX or rock_forward < -25:
            rock_done = True
            log('left_rock_end', reason='near_or_behind', frame=seq, target=rock_point)
          else:
            target, kind = rock_point, 'LEFT ROCK'
      desired, forward, lateral = steering(target, span) if target is not None else ('', None, None)
      recovery_window = bool(recovery_key and blind_until is not None)
      recovering = recovery_window and now < blind_until
      blind_active = blind_until is not None and now < blind_until
      has_obstacle = bool(obstacle_mask is not None and obstacle_mask.any())
      if target is None and has_obstacle and not blind_key and not recovery_window and not map_dirty:
        # Reuse a map position only while it is still current.
        blind_key = ('wd' if preview else
                     map_approach_command(nav, grid, clearance, edge, pos, area, speed)[0])
      motion_mode, wanted = approach_intent(target, desired, has_obstacle, blind_key,
                                             blind_active, recovery_window, recovering)
      if motion_mode in ('TARGET', 'OBSTACLE') and blind_until is not None:
        log('map_approach_handoff', source=kind if motion_mode == 'TARGET' else 'OBSTACLE SEARCH',
            target=target)
        blind_until = blind_start = None
        blind_stagnant = 0
        blind_active = False
      if motion_mode == 'TARGET':
        blind_key = ''
      if motion_mode == 'OBSTACLE':
        kind = 'OBSTACLE SEARCH'
        if obstacle_search_started is None:
          obstacle_search_started = now
          log('obstacle_handoff', heading=wanted, obstacles=len(obstacle_boxes))
      elif obstacle_search_started is not None:
        log('obstacle_search_end', reason=motion_mode, source=kind)
        obstacle_search_started = None
      rock_active = kind == 'LEFT ROCK' and motion_mode == 'TARGET'
      if rock_active and rock_started is None:
        rock_started = now
        log('left_rock_start', frame=seq, target=target)
      lookahead = min(LOOKAHEAD, max(40, math.ceil(math.dist(target, PLAYER_FOOT)))) if rock_active else LOOKAHEAD
      gate_depth_reached = bool(kind == 'PILLAR GATE' and forward is not None and forward <= 0)
      excluded = (recovery_key,) if recovering else ()
      if gate_depth_reached and motion_mode == 'TARGET' and desired in ('a', 'd'):
        # Do not advance or retreat when only lateral alignment remains.
        excluded = tuple(k for k in MASKS if k and k != desired)
      key = avoid(wanted, None if recovering else target, obstacle_mask, PLAYER_FOOT,
                  FORWARD_AXIS, RIGHT_AXIS, excluded=excluded, lookahead=lookahead)
      blocked = bool(wanted and not key)
      if wanted and key != wanted:
        log('obstacle_avoid', frame=seq, desired=wanted, selected=key or 'STOP',
            target=target, obstacles=len(obstacle_boxes))
      lost = 0 if desired or motion_mode == 'OBSTACLE' else lost + 1
      # Track a nearby obstacle when there is no stair/gate to track.
      anchor = target if motion_mode == 'TARGET' else None
      if motion_mode == 'OBSTACLE' and obstacle_boxes:
        anchor = min((center(b['rect']) for b in obstacle_boxes),
                     key=lambda point: math.dist(point, PLAYER_FOOT))
      if motion_mode != visual_mode:
        visual_anchor, visual_progress = None, now
        visual_mode = motion_mode
      if anchor is not None and key and motion_mode in ('TARGET', 'OBSTACLE'):
        if visual_anchor is None or math.dist(visual_anchor, anchor) >= 12:
          visual_anchor, visual_progress = anchor, now
      else:
        visual_anchor, visual_progress = None, now
      stalled = bool(anchor is not None and key and motion_mode in ('TARGET', 'OBSTACLE') and
                     now - visual_progress >= VISUAL_STALL_SECONDS)
      search_due = bool(obstacle_search_started is not None and
                        now - obstacle_search_started >= OBSTACLE_SEARCH_SECONDS)
      if rock_active and (stalled or blocked):
        rock_done = True
        log('left_rock_end', reason='stalled_or_blocked', frame=seq)
      gate_passed = gate_depth_reached and abs(lateral) <= max(20, span * GATE_LATERAL_RATIO)
      if not preview:
        set_key(key if not (stalled or search_due) else '')
        if key and not (stalled or search_due):
          map_dirty = True
          last_motion_key = key
      show(frame, stairs, pillars, target, kind, key if not (stalled or search_due) else '', gate, elapsed, floors)
      log('scan', frame=seq, source=kind, target=target, key=desired, forward=forward, lateral=lateral,
          pillars=len(pillars), stairs=len(stairs), pillar_boxes=pillars, stair_boxes=stairs,
          obstacles=len(obstacle_boxes), selected_key=key, motion_mode=motion_mode, heading=wanted,
          active_key=next(k for k, v in MASKS.items() if v == mask))
      if not preview and gate_passed and not recovering:
        set_key('')
        phase = 'CORRIDOR'
        corridor_map_verified = False
        log('entry_confirmed', method='yolo_pillar_center', map_verified=False,
            target=target, forward=forward, lateral=lateral, span=span)
        break
      if not preview and (stalled or blocked or gate_passed or search_due or
                          (blind_until is not None and now >= blind_until) or
                          (blind_until is None and lost >= MAX_LOST_SCANS)):
        set_key('')
        if search_due:
          log('obstacle_search_end', reason='search_timeout', source=kind)
        obstacle_search_started = None
        if map_dirty:
          pos, index, offset = map_position(pos)
          map_dirty = False
        if blind_start is not None:
          before_index, before_distance, goal = blind_start
          if index > before_index or nav.distance(pos, nav.to_pixel(goal)) < before_distance - .5:
            blind_stagnant = 0
          else:
            blind_stagnant += 1
          if blind_stagnant >= MAX_BLIND_STAGNANT:
            raise RuntimeError('통로 입구 지도 보조 이동 정체')
        blind_until = blind_start = None
        if entered(index, offset) or junction.reached(nav, grid, edge, pos, nodes):
          phase = 'CORRIDOR'
          log('entry_confirmed', method='map', map_verified=True, position=pos, index=index)
          break
        if recovery_window and not (stalled or blocked) and desired:
          # Recovery was completed and the map verified. Reacquire before moving.
          recovery_key = None
          visual_anchor = None
          previous_gate = previous_stair = None
          gate_count = lost = 0
          continue
        if blind_moves >= MAX_BLIND_MOVES:
          raise RuntimeError('통로 입구 지도 보조 이동 횟수 초과')
        if stalled or blocked:
          recoveries += 1
          if recoveries > MAX_AVOID_RECOVERIES:
            raise RuntimeError('장애물 우회 횟수 초과')
          recovery_key = last_motion_key if stalled else wanted
          log('obstacle_recovery', reason='stationary_target' if stalled else 'no_clear_direction',
              blocked_key=recovery_key, position=pos, count=recoveries)
        else:
          recovery_key = None
        blind_key, ms, goal = map_approach_command(nav, grid, clearance, edge, pos, area, speed,
                                                    blocked_key=recovery_key)
        blind_moves += 1
        blind_start = (index, nav.distance(pos, nav.to_pixel(goal)), goal)
        log('map_approach', position=pos, goal=nav.to_pixel(goal), key=blind_key, ms=ms, count=blind_moves)
        # Use the most recent obstacle mask for the first input as well.
        first_key = avoid(blind_key, None, obstacle_mask, PLAYER_FOOT, FORWARD_AXIS, RIGHT_AXIS,
                          excluded=(recovery_key,) if recovery_key else ())
        if not first_key:
          raise RuntimeError('장애물 회피 가능한 방향 없음')
        set_key(first_key)
        last_motion_key = first_key
        map_dirty = True
        blind_until = time.monotonic() + ms / 1000
        lost = 0
        visual_anchor = None
        previous_gate = previous_stair = None
        gate_count = 0
      # Continue scanning while the blind movement is active. The deadline
      # is checked every scan; never keep a blind key held through the map.
      active = next(k for k, v in MASKS.items() if v == mask)
      delay = max(0., SCAN_INTERVAL - (time.monotonic() - cycle))
      if blind_until is not None:
        remaining = max(0., blind_until - time.monotonic())
        # Finish a short remaining slice rather than start an extra scan
        # which could hold the movement key past the 1s deadline.
        delay = remaining if remaining <= SCAN_INTERVAL else min(delay, remaining)
      wait(delay, active)
      if blind_until is not None and time.monotonic() >= blind_until:
        set_key('')

    # Keep W held across consecutive patterns. Scan for a floor marker during
    # the traversal; use the map only if floor detection is delayed.
    stagnant = corrections = 0
    best_index = index
    floor_recoveries = moves = 0
    initial_corridor = True
    while phase in ('CORRIDOR', 'FLOOR'):
      floor_previous = None
      floor_seen = 0
      corridor_started = last_check = time.monotonic()
      last_floor_seen = last_check
      corridor_dirty = not corridor_map_verified
      if initial_corridor:
        initial_corridor = False
        if phase == 'CORRIDOR' and not (corridor_map_verified and junction.reached(nav, grid, edge, pos, nodes)):
          if corridor_map_verified and (index < edge['entry_index'] or offset > 18):
            raise RuntimeError(f'통로 경로 이탈: {pos}')
          overlay.show('R01 -> J01', f'CORRIDOR | FLOOR SCAN DELAY {J01_FLOOR_SCAN_DELAY_SECONDS:g}s')
          if show_overlay and overlay.proc is None:
            raise RuntimeError('디버그 오버레이 중단')
          log('corridor_floor_delay', seconds=J01_FLOOR_SCAN_DELAY_SECONDS)
          corridor_started = last_check = last_floor_seen = time.monotonic()
          deadline = corridor_started + J01_FLOOR_SCAN_DELAY_SECONDS
          while time.monotonic() < deadline:
            keys.check()
            now = time.monotonic()
            if now - started > MAX_SECONDS:
              raise RuntimeError('이동 최대 시간 초과')
            key, remaining = corridor_slot(now - corridor_started)
            wait(min(remaining, max(0., deadline - now)), key)
          corridor_dirty = True
          log('corridor_floor_scan_enabled', elapsed=round(time.monotonic()-corridor_started, 3))
      while phase == 'CORRIDOR':
        keys.check()
        if time.monotonic() - started > MAX_SECONDS:
          raise RuntimeError('이동 최대 시간 초과')
        cycle = time.monotonic()
        if corridor_map_verified and (index < edge['entry_index'] or offset > 18):
          raise RuntimeError(f'통로 경로 이탈: {pos}')
        frame, _, _, floors, elapsed = observe('floor')
        floor = choose_floor(floors, floor_previous)
        if floor is None:
          floor_seen, floor_previous = 0, None
        else:
          floor_seen += 1
          floor_previous = center(floor)
          last_floor_seen = time.monotonic()
          if floor_seen <= FLOOR_CENTER_SCANS:
            save_floor_candidate(frame, floors, floor)
            log('floor_candidate', frame=seq, box=floor, consecutive=floor_seen)
        if floor_seen >= FLOOR_CENTER_SCANS:
          # C01 entry was verified; the next floor marker is assumed to be J01.
          phase = 'FLOOR'
          log('floor_handoff', position=pos, target=floor_previous, frame=seq, box=floor,
              map_verified_near=False, identification='route_floor')
          break
        if corridor_map_verified and not corridor_dirty and junction.reached(nav, grid, edge, pos, nodes):
          set_key('')
          show(frame, [], [], floor_previous, 'J01 FLOOR SEARCH', '', None, elapsed, floors)
          if time.monotonic() - max(last_check, last_floor_seen) > 2.0:
            raise RuntimeError('J01 도착 영역에서 문양 미검출')
          wait(max(0., SCAN_INTERVAL - (time.monotonic() - cycle)))
          continue
        now = time.monotonic()
        check_interval = NEAR_MAP_SECONDS if nav.distance(pos, marker) <= 30 else CORRIDOR_MAP_SECONDS
        if corridor_dirty and now - max(last_check, last_floor_seen) >= check_interval:
          pos, index, offset = map_position(pos, 160)
          if not corridor_map_verified and (index < edge['entry_index'] or offset > 18):
            raise RuntimeError(f'통로 경로 이탈: {pos}')
          corridor_map_verified = True
          corridor_dirty = False
          last_check = time.monotonic()
          if index > best_index:
            best_index, stagnant = index, 0
          else:
            stagnant += 1
          if stagnant >= 4:
            raise RuntimeError('통로 이동 정체')
          if not junction.reached(nav, grid, edge, pos, nodes):
            wall = junction.wall_move(edge, pos)
            if wall or stagnant:
              if corrections >= MAX_CORRECTIONS:
                raise RuntimeError('통로 보정 한도 초과')
              key, ms = wall or nav.local_command(grid, clearance, pos, goals, area, speed, set())[:2]
              seconds = min(600, ms) / 1000
              corrections += 1
              log('wall_correction', key=key, seconds=seconds, position=pos, count=corrections)
              wait(seconds, key)
              set_key('')
              corridor_dirty = True
          corridor_started = time.monotonic()
          continue
        key, _ = corridor_slot(now - corridor_started)
        set_key(key)
        corridor_dirty = True
        show(frame, [], [], floor_previous, 'CORRIDOR', key, None, elapsed, floors)
        log('corridor_scan', frame=seq, key=key, floors=len(floors), target=floor_previous)
        # Update the pulse at its boundary during the interval between scans.
        scan_deadline = cycle + SCAN_INTERVAL
        while time.monotonic() < scan_deadline:
          now = time.monotonic()
          key, remaining = corridor_slot(now - corridor_started)
          set_key(key)
          wait(min(remaining, max(0., scan_deadline - now)), key)

      # J01 is inferred from the verified corridor; stop at the visual floor center.
      centered = missing = 0
      # Keep the candidate from the last corridor scan as the initial track.
      while phase == 'FLOOR':
        keys.check()
        if time.monotonic() - started > MAX_SECONDS:
          raise RuntimeError('이동 최대 시간 초과')
        cycle = time.monotonic()
        frame, _, _, floors, elapsed = observe('floor')
        box = choose_floor(floors, floor_previous)
        if box is None:
          set_key('')
          missing += 1
          centered = 0
          if missing == 2:
            floor_previous = None
          if missing >= MAX_LOST_SCANS:
            if floor_recoveries >= MAX_FLOOR_RECOVERIES:
              raise RuntimeError('J01 문양 재탐색 횟수 초과')
            floor_recoveries += 1
            log('floor_recovery', reason='floor_lost', frame=seq, count=floor_recoveries)
            pos, index, offset = map_position(pos, 160)
            corridor_map_verified = True
            if index < edge['entry_index'] or offset > 18:
              raise RuntimeError(f'문양 재탐색 중 통로 경로 이탈: {pos}')

            # 추가 시작
            if nav.distance(pos, marker) <= J01_MAP_ARRIVAL_RADIUS:
              log('arrived', target='J01', method='map_floor_recovery',
                  position=pos)
              overlay.show('COMPLETE', 'J01 MAP ARRIVAL')
              return True
            # 추가 끝

            if index > best_index:
              best_index, stagnant = index, 0
            phase = 'CORRIDOR'
            log('floor_recovery_resume', position=pos, index=index,
                reached=junction.reached(nav, grid, edge, pos, nodes))
            break
          show(frame, [], [], None, 'J01 FLOOR LOST', '', None, elapsed, floors)
          wait(SCAN_INTERVAL)
          continue
        missing = 0
        floor_previous = center(box)
        key, ms, f, l = floor_command(box, J01_CENTER_RATIO)
        show(frame, [], [], floor_previous, 'J01 FLOOR', key, None, elapsed, floors)
        log('floor_scan', frame=seq, target=floor_previous, key=key, forward=f, lateral=l, box=box)
        if not key:
          set_key('')
          centered += 1
          if centered >= FLOOR_CENTER_SCANS:
            log('arrived', target='J01', method='yolo_floor_center', center=floor_previous,
                map_position_before_alignment=pos, map_verified_near=False, identification='route_floor')
            overlay.show('COMPLETE', 'J01 FLOOR CENTERED')
            return True
          wait(SCAN_INTERVAL)
          continue
        centered = 0
        if moves >= MAX_FLOOR_MOVES:
          raise RuntimeError('J01 문양 중앙 정렬 횟수 초과')
        moves += 1
        set_key(key)
        wait(max(0., SCAN_INTERVAL - (time.monotonic() - cycle)), key)
  except (recorder.Cancelled, KeyboardInterrupt) as exc:
    log('cancelled', error=str(exc))
    return False
  except Exception as exc:
    import traceback
    log('stopped', error=str(exc), traceback=traceback.format_exc())
    return False
  finally:
    try:
      if serial_used:
        try:
          set_key('', force=True)
        except Exception as exc:
          log('release_failed', error=str(exc))
          if keep_serial:
            raise
        finally:
          if not keep_serial:
            close_serial()
    finally:
      try:
        overlay.close()
      finally:
        if own_capture:
          capture_session.close()
      print('진단 파일:', run_dir)


def main():
  parser = argparse.ArgumentParser(description='R01 -> J01 YOLO 이동 테스트')
  parser.add_argument('--preview', action='store_true', help='Arduino 입력 없이 방향 표시')
  parser.add_argument('--device', default='0')
  args = parser.parse_args()
  return run(args.preview, int(args.device) if args.device.isdigit() else args.device)


if __name__ == '__main__':
  main()
