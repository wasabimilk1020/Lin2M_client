# -*- coding: utf-8 -*-
"""J01 -> J02: scan for the next floor marker during corridor traversal."""
import argparse
from debug_cleanup import new_debug_run
import json
import time
from datetime import datetime
from pathlib import Path
from ..paths import RUNS

from .pattern_scan import scan_corridor
from .yolo_r01_j01 import (
  PLAYER_FOOT, SCAN_INTERVAL, HEARTBEAT, MAX_SCAN_SECONDS, MAX_SECONDS,
  MAX_LOST_SCANS, MAX_FLOOR_MOVES, MAX_FLOOR_RECOVERIES, FLOOR_CENTER_SCANS,
  FLOOR_CONFIRM_RADIUS, MASKS, choose_floor, center, floor_command, box_mark,
  retry_map_position,
)

BASE = Path(__file__).resolve().parent
CORRIDOR_PATTERN = (('d', .55), ('sd', .25))
CORRIDOR_SECONDS = 9.0
J02_CENTER_RATIO = .30
MAX_MAP_CORRECTIONS = 8
MAX_STAGNANT = 4


def corridor_slot(elapsed):
  remaining = elapsed % sum(seconds for _, seconds in CORRIDOR_PATTERN)
  for key, seconds in CORRIDOR_PATTERN:
    if remaining < seconds:
      return key, seconds - remaining
    remaining -= seconds
  return CORRIDOR_PATTERN[0]


def run(preview=False, device=0, weights=None, auto_start=False, shared_floor=None,
        keep_serial=False, show_overlay=True, r05_exit=False, debug_run=None, capture_session=None):
  import cv2
  from yolo_navigation.model_cache import load_model
  from yolo_navigation.scan_timing import predict, scan_times
  from waypoint_navigation import c01_route as recorder
  from . import junction_arrival as junction
  from waypoint_navigation import waypoint_navigation as nav
  from waypoint_navigation.debug_overlay import Overlay
  from waypoint_navigation.game_capture import YoloCapture
  from waypoint_navigation.settings import GAME_REGION, MAP_REGION
  from .yolo_live_test import MODEL_PATH
  from .yolo_pillar_live_test import suppress_duplicates

  if not preview:
    from serial_comm import send_and_wait, close_serial
    full_map, _, grid, clearance, nodes, _ = nav.load_cached_data()
    edge = nodes['J01']['segments']['J02']
    area = nav.path_area(grid, edge['path'], 6)
    following = 'R05' if r05_exit else None
    goals = junction.goals(nav, grid, edge, following)
    start_marker = junction.point(nodes['J01']['pixel'])
    marker = junction.point(nodes['J02']['pixel'])
    speed = {key: nav.INITIAL_SPEED for key in nav.MOVE_DIRECTIONS.values()}
    nav.position.MAP_REGION = MAP_REGION

  if shared_floor is None:
    model_paths = [RUNS / f'floor_pattern_v{version}' / 'weights' / 'best.pt'
                   for version in (9, 7, 6, 5)]
    model_path = Path(weights) if weights else next((p for p in model_paths if p.is_file()), MODEL_PATH)
    if not model_path.is_file():
      raise FileNotFoundError(model_path)
    model = load_model(model_path, device)
  else:
    model_path, model = shared_floor
  debug_run = debug_run or new_debug_run()
  run_dir = debug_run / 'j01_j02'
  run_dir.mkdir(exist_ok=True)
  keys = recorder.WindowsKeys()
  overlay = Overlay(GAME_REGION, enabled=show_overlay)
  own_capture = capture_session is None
  if own_capture:
    capture_session = YoloCapture(GAME_REGION)
  mask, last_send, serial_used = 0, 0., False
  seq = 0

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
    end = time.monotonic() + max(0., seconds)
    while time.monotonic() < end:
      keys.check()
      set_key(key)
      time.sleep(min(.03, max(0., end - time.monotonic())))

  def map_position(previous=None):
    set_key('')
    keys.check()
    overlay.show('MAP CHECK', 'J01 -> J02')

    def capture():
      with overlay.hidden():
        return nav.position.capture_position(full_map, str(run_dir / f'map_{time.time_ns()}.png'))

    def validate(position):
      if previous is not None and nav.distance(previous, position) > 160:
        raise ValueError(f'비정상 지도 위치 변화: {previous} -> {position}')
      try:
        snap = nav.nearest_open(grid, position)
      except RuntimeError as exc:
        if not str(exc).startswith('현재 위치 주변 이동 가능 격자 없음'):
          raise
        raise ValueError(str(exc)) from exc
      index, offset = nav.progress(edge['path'], position)
      if not area[snap[1], snap[0]] or offset > 18:
        raise ValueError(f'J01-J02 이동 구역 이탈: {position}')
      if previous is None and nav.distance(position, start_marker) > FLOOR_CONFIRM_RADIUS:
        raise ValueError(f'J01 시작 위치 불일치: {position}')
      return position, index, offset

    def on_retry(attempt, error):
      log('map_retry', attempt=attempt, error=error)
      overlay.show('MAP RETRY', str(attempt))

    pos, index, offset = retry_map_position(capture, validate, on_retry, keys.check)
    log('map', position=pos, index=index, offset=round(offset, 1))
    return pos, index, offset

  def observe(*, moving=False):
    nonlocal seq
    keys.check()
    began = time.monotonic()
    frame = capture_session.grab(overlay)
    captured = time.monotonic()
    timing = {}
    result = predict(model, timing, source=frame, imgsz=512, conf=.25, device=device, verbose=False)
    floors = suppress_duplicates(result.boxes.data.cpu().tolist())
    keys.check()
    finished = time.monotonic()
    elapsed = finished - began
    if elapsed > MAX_SCAN_SECONDS and not preview:
      if not moving:
        set_key('')
      log('yolo_timing', frame=seq+1, mode='floor', **scan_times(began, captured, finished, timing))
      raise RuntimeError(f'YOLO 스캔 지연: {elapsed:.2f}s')
    seq += 1
    log('yolo_timing', frame=seq, mode='floor', **scan_times(began, captured, finished, timing))
    return frame, floors, elapsed

  def show(frame, floors, box, kind, key, elapsed):
    boxes = [{'rect': list(map(round, b[:4])), 'label': f'FLOOR {b[4]:.0%}',
              'color': '#60cfff'} for b in floors]
    if box is not None:
      boxes.append(box_mark(center(box), 'FLOOR TARGET', '#ff80d0'))
    boxes.append(box_mark(PLAYER_FOOT, 'PLAYER', '#ffffff'))
    overlay.show('PREVIEW' if preview else 'J01 -> J02',
                 f'{kind} | {key.upper() or "STOP"} | {elapsed*1000:.0f}ms', boxes)
    if show_overlay and overlay.proc is None:
      raise RuntimeError('디버그 오버레이 중단')
    if seq % 5 == 1 or not key:
      cv2.imwrite(str(run_dir / f'{seq:04d}_raw.jpg'), frame)

  def observe_gate(frame, landmarks):
    began = time.monotonic()
    timing = {}
    rows = landmarks.boxes(frame, 0, device, timing=timing)
    x = landmarks.gate_x(rows)
    finished = time.monotonic()
    log('yolo_timing', frame=seq, mode='gate', frame_reused=True,
        **scan_times(began, began, finished, timing))
    return rows, x, finished - began

  def show_gate(frame, rows, x, status, elapsed, key=''):
    boxes = [{'rect': list(map(round, b[:4])), 'label': f'BRAZIER {b[4]:.0%}',
              'color': '#ff9f43'} for b in rows]
    dx = None if x is None else x - PLAYER_FOOT[0]
    detail = f'{status} | {key.upper() or "STOP"} | {elapsed*1000:.0f}ms'
    if dx is not None:
      y = sum((b[1] + b[3]) / 2 for b in rows) / len(rows)
      boxes.append(box_mark((x, y), 'GATE CENTER', '#ff80d0'))
      detail += f' | DX {dx:+.0f}px'
    boxes.append(box_mark(PLAYER_FOOT, 'PLAYER', '#ffffff'))
    overlay.show('J02 BRAZIERS', detail, boxes)
    if show_overlay and overlay.proc is None:
      raise RuntimeError('디버그 오버레이 중단')
    log('gate_scan', frame=seq, status=status, boxes=rows, center_x=x, dx=dx, key=key)
    marked = frame.copy()
    for b in boxes:
      x1, y1, x2, y2 = b['rect']
      color = tuple(int(b['color'][i:i+2], 16) for i in (5, 3, 1))
      cv2.rectangle(marked, (x1, y1), (x2, y2), color, 2)
      cv2.putText(marked, b['label'], (x1, max(15, y1-5)),
                  cv2.FONT_HERSHEY_SIMPLEX, .5, color, 1, cv2.LINE_AA)
    cv2.putText(marked, detail, (15, 30), cv2.FONT_HERSHEY_SIMPLEX,
                .6, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.imwrite(str(run_dir / f'{seq:04d}_raw.jpg'), frame)
    cv2.imwrite(str(run_dir / f'{seq:04d}_gate.jpg'), marked)

  try:
    if show_overlay and overlay.proc is None:
      raise RuntimeError('디버그 오버레이 시작 실패')
    log('model', path=str(model_path), shared=shared_floor is not None)
    if preview:
      print('문양 인식 미리보기(입력 없음). F12 종료.')
      previous = None
      while True:
        cycle = time.monotonic()
        frame, floors, elapsed = observe()
        box = choose_floor(floors, previous)
        previous = center(box) if box is not None else None
        key = floor_command(box, J02_CENTER_RATIO)[0] if box is not None else ''
        show(frame, floors, box, 'J02 FLOOR', key, elapsed)
        wait(SCAN_INTERVAL - (time.monotonic() - cycle))

    if auto_start:
      print('J01 -> J02 자동 이동 시작. F12 중단.')
      keys.check()
    else:
      print('J01 문양 중앙에서 시작. 북쪽 고정, 기존 줌, 자동 사냥/탑승 해제, 지도 닫기.')
      print('게임 창 활성화 후 F8 시작, F12 중단.')
      overlay.show('READY', 'J01 -> J02 | F8 start | F12 stop')
      recorder.wait_for_start(keys)
    if not capture_session.started:
      log('capture_backend', **capture_session.start())
    set_key('', force=True)
    if auto_start:
      pos = start_marker
      log('start_assumed', position=pos, source='previous_stage', map_verified=False)
    else:
      pos, index, offset = map_position()
    started = time.monotonic()
    log('corridor_start', pattern=CORRIDOR_PATTERN, seconds=CORRIDOR_SECONDS)
    candidate = scan_corridor(CORRIDOR_SECONDS, corridor_slot, set_key, keys.check,
                              lambda: observe(moving=True), show, log, scan_delay=4.0)
    log('corridor_end', seconds=round(time.monotonic() - started, 3),
        reason='floor' if candidate is not None else 'timeout')
    phase = 'FLOOR' if candidate is not None else 'SEARCH'
    previous = center(candidate) if candidate is not None else None
    if candidate is not None:
      log('floor_handoff', frame=seq, target=previous, box=candidate,
          identification='route_floor', map_verified_near=False)
    seen = missing = centered = moves = corrections = recoveries = stagnant = 0
    gate_moves = 0
    best_distance = nav.distance(pos, marker)
    while True:
      keys.check()
      if time.monotonic() - started > MAX_SECONDS:
        raise RuntimeError('J01-J02 이동 최대 시간 초과')
      cycle = time.monotonic()
      frame, floors, elapsed = observe()
      box = choose_floor(floors, previous)
      key = ''
      if box is None:
        set_key('')
        seen = centered = 0
        missing += 1
        if missing >= 2:
          previous = None
        if missing >= MAX_LOST_SCANS:
          if r05_exit and gate_moves <= 6:
            from . import route_landmarks as landmarks
            if landmarks.weight_path().is_file():
              rows, x, gate_elapsed = observe_gate(frame, landmarks)
              show_gate(frame, rows, x, 'CANDIDATE' if x is not None else
                        'REJECTED' if rows else 'NOT FOUND', elapsed + gate_elapsed)
              if x is not None:
                wait(SCAN_INTERVAL)
                fresh, candidates, fresh_elapsed = observe()
                fresh_floor = choose_floor(candidates, previous)
                if fresh_floor is not None:
                  show(fresh, candidates, fresh_floor, 'FLOOR REDETECTED', '', fresh_elapsed)
                  missing = 0
                  continue
                rows, confirmed, gate_elapsed = observe_gate(fresh, landmarks)
                gate_total = fresh_elapsed + gate_elapsed
                keys.check()
                if confirmed is not None and abs(confirmed-x) <= 35:
                  dx = confirmed - PLAYER_FOOT[0]
                  if abs(dx) <= 40:
                    show_gate(fresh, rows, confirmed, 'ARRIVED', gate_total)
                    log('arrived', target='J02', method='gate_aligned', x=confirmed)
                    return True
                  if gate_moves < 6:
                    gate_moves += 1
                    key = 'd' if dx > 0 else 'a'
                    show_gate(fresh, rows, confirmed, 'ALIGN', gate_total, key)
                    log('gate_align', key=key, dx=dx, attempt=gate_moves)
                    wait(.12, key)
                    set_key('')
                    wait(.20)
                    continue
                  show_gate(fresh, rows, confirmed, 'ALIGN LIMIT', gate_total)
                else:
                  show_gate(fresh, rows, confirmed, 'UNSTABLE' if confirmed is not None else
                            'REJECTED' if rows else 'NOT FOUND', gate_total)
          if phase == 'FLOOR':
            recoveries += 1
            log('floor_recovery', count=recoveries, frame=seq)
            if recoveries > MAX_FLOOR_RECOVERIES:
              raise RuntimeError('J02 문양 재탐색 횟수 초과')
          pos, index, offset = map_position(pos)
          if junction.reached(nav, grid, edge, pos, nodes, following):
            log('arrived', target='J02', method='map_fallback', position=pos)
            overlay.show('COMPLETE', 'J02 MAP ARRIVED')
            return True
          phase, previous = 'SEARCH', None
          missing = seen = centered = 0
          distance = nav.distance(pos, marker)
          if distance < best_distance - .5:
            best_distance, stagnant = distance, 0
          else:
            stagnant += 1
          if stagnant >= MAX_STAGNANT:
            raise RuntimeError('J02 지도 보조 이동 정체')
          if corrections >= MAX_MAP_CORRECTIONS:
            raise RuntimeError('J02 지도 보조 이동 횟수 초과')
          correction_goals = goals
          if r05_exit and not (junction.J02_R05_X[0] <= pos[0] <= junction.J02_R05_X[1]):
            gx = nav.to_grid(pos)[0]
            correction_goals = {cell for cell in goals if cell[0] != gx}
          key, ms = nav.local_command(grid, clearance, pos, correction_goals, area, speed, set())[:2]
          corrections += 1
          log('map_correction', position=pos, key=key, ms=min(600, ms), count=corrections)
          wait(min(600, ms) / 1000, key)
          set_key('')
          continue
      else:
        missing = 0
        previous = center(box)
        if phase == 'SEARCH':
          seen += 1
          cv2.imwrite(str(run_dir / f'{seq:04d}_floor_candidate.jpg'), frame)
          if seen >= FLOOR_CENTER_SCANS:
            phase = 'FLOOR'
            log('floor_handoff', frame=seq, target=previous, box=box,
                identification='route_floor', map_verified_near=False)
        if phase == 'FLOOR':
          key, ms, f, l = floor_command(box, J02_CENTER_RATIO)
          log('floor_scan', frame=seq, target=previous, key=key, forward=f, lateral=l, box=box)
          if not key:
            set_key('')
            centered += 1
            if centered >= FLOOR_CENTER_SCANS:
              log('arrived', target='J02', method='yolo_floor_center', center=previous)
              overlay.show('COMPLETE', 'J02 FLOOR CENTERED')
              return True
          else:
            centered = 0
            if moves >= MAX_FLOOR_MOVES:
              raise RuntimeError('J02 문양 중앙 정렬 횟수 초과')
            moves += 1
      set_key(key)
      show(frame, floors, box, phase, key, elapsed)
      log('scan', frame=seq, phase=phase, floors=len(floors), target=previous, key=key)
      wait(SCAN_INTERVAL - (time.monotonic() - cycle), key)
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
  parser = argparse.ArgumentParser(description='J01 -> J02 YOLO 이동 테스트')
  parser.add_argument('--preview', action='store_true')
  parser.add_argument('--device', default='0')
  parser.add_argument('--weights', default=None)
  args = parser.parse_args()
  return run(args.preview, int(args.device) if args.device.isdigit() else args.device, args.weights)


if __name__ == '__main__':
  main()
