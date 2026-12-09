# -*- coding: utf-8 -*-
import ctypes
import json
import os
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ROUTE_FILE = BASE_DIR / 'c01_route.json'
REPORT_FILE = BASE_DIR / 'c01_replay_results.jsonl'
KEYS = (('w', 0x57), ('a', 0x41), ('s', 0x53), ('d', 0x44))
F8, F9, F12 = 0x77, 0x78, 0x7B
POLL_SECONDS = 0.002
HEARTBEAT_SECONDS = 0.4
MAX_SECONDS = 300
WAIT_START_SECONDS = 120


class Cancelled(Exception):
  pass


class WindowsKeys:
  def __init__(self):
    if os.name != 'nt':
      raise RuntimeError('Windows 전용 프로그램입니다.')
    self.user32 = ctypes.windll.user32
    self.user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    self.user32.GetAsyncKeyState.restype = ctypes.c_short
    self.user32.GetForegroundWindow.restype = ctypes.c_void_p
    self.window = self.user32.GetForegroundWindow()
    if not self.window:
      raise RuntimeError('게임 창을 확인할 수 없습니다.')

  def down(self, vk):
    return bool(self.user32.GetAsyncKeyState(vk) & 0x8000)

  def mask(self):
    return sum(1 << i for i, (_, vk) in enumerate(KEYS) if self.down(vk))

  def check(self):
    if self.down(F12):
      raise Cancelled('F12 취소')
    if self.user32.GetForegroundWindow() != self.window:
      raise Cancelled('게임 창이 비활성화되어 중단')


@contextmanager
def timer_resolution():
  winmm = ctypes.windll.winmm
  result = winmm.timeBeginPeriod(1)
  try:
    if result != 0:
      print('주의: 1ms 타이머 설정 실패, Windows 기본 타이머 사용')
    yield
  finally:
    if result == 0:
      winmm.timeEndPeriod(1)


def key_names(mask):
  return ''.join(key for i, (key, _) in enumerate(KEYS) if mask & (1 << i)) or '-'


def wait_for_start(keys):
  deadline = time.monotonic() + WAIT_START_SECONDS
  while keys.down(F8):
    keys.check()
    if time.monotonic() >= deadline:
      raise Cancelled('F8 대기 시간 초과')
    time.sleep(POLL_SECONDS)
  while True:
    keys.check()
    if time.monotonic() >= deadline:
      raise Cancelled('F8 대기 시간 초과')
    if keys.down(F8):
      if keys.mask() or keys.down(F9):
        raise Cancelled('WASD와 F9를 모두 뗀 뒤 F8을 누르세요.')
      return
    time.sleep(POLL_SECONDS)


def record_events(keys, clock=time.perf_counter, sleep=time.sleep):
  start = clock()
  events = [[0, 0]]
  last = 0
  while True:
    keys.check()
    elapsed = clock() - start
    if elapsed >= MAX_SECONDS:
      raise Cancelled('녹화 최대 시간 초과 (300초)')
    ms = int(round(elapsed * 1000))
    if keys.down(F9):
      if last:
        events.append([ms, 0])
      if not any(mask for _, mask in events):
        raise ValueError('기록된 이동 입력이 없습니다.')
      return events, ms
    mask = keys.mask()
    if mask != last:
      events.append([ms, mask])
      last = mask
    sleep(POLL_SECONDS)


def validate_route(route):
  if route.get('version') != 1:
    raise ValueError('지원하지 않는 녹화 파일 형식')
  duration = route.get('duration_ms')
  events = route.get('events')
  if type(duration) is not int or not 0 < duration <= MAX_SECONDS * 1000:
    raise ValueError('녹화 시간 범위 오류')
  if not isinstance(events, list) or not events or events[0] != [0, 0]:
    raise ValueError('녹화 시작/종료 키 상태 오류')
  prev = -1
  for event in events:
    if not isinstance(event, list) or len(event) != 2:
      raise ValueError('잘못된 이벤트')
    ms, mask = event
    if type(ms) is not int or not prev <= ms <= duration or type(mask) is not int or not 0 <= mask <= 15:
      raise ValueError('잘못된 이벤트 시간/키 상태')
    prev = ms
  if events[-1][1] != 0:
    raise ValueError('녹화 종료 키 상태 오류')
  if not any(mask for _, mask in events):
    raise ValueError('이동 입력 없음')
  first = next(i for i, (_, mask) in enumerate(events) if mask)
  last = max(i for i, (_, mask) in enumerate(events) if mask) + 1
  offset = events[first][0]

  events = [[0, 0]] + [[ms - offset, mask] for ms, mask in events[first:last + 1]]
  return events, events[-1][0]


def replay_events(events, duration, send_state, check, clock=time.perf_counter, sleep=time.sleep):
  start = clock()
  last_sent = start
  mask = 0
  max_late_ms = 0
  for ms, new_mask in events:
    deadline = start + ms / 1000.0
    while True:
      check()
      now = clock()
      if now >= deadline:
        break
      if mask and now - last_sent >= HEARTBEAT_SECONDS:
        send_state(mask)
        last_sent = clock()
      else:
        sleep(min(POLL_SECONDS, deadline - now))
    max_late_ms = max(max_late_ms, (clock() - deadline) * 1000)
    # 큰 통신 지연 발생 시 밀린 이동 입력을 한꺼번에 보내지 않는다.
    if max_late_ms > 250:
      raise RuntimeError('키 입력 재현 지연 250ms 초과')
    if new_mask != mask:
      send_state(new_mask)
      last_sent = clock()
      mask = new_mask
  deadline = start + duration / 1000.0
  while clock() < deadline:
    check()
    sleep(min(POLL_SECONDS, max(0, deadline - clock())))
  check()
  return round(max_late_ms, 1)


def save_route(route):
  validate_route(route)
  if ROUTE_FILE.exists():
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backup_dir = BASE_DIR / 'route_backups'
    backup_dir.mkdir(exist_ok=True)
    backup = backup_dir / ('c01_route_' + stamp + '.json')
    backup.write_bytes(ROUTE_FILE.read_bytes())
    print('기존 녹화 백업:', backup.name)
  temp = ROUTE_FILE.with_suffix('.tmp')
  temp.write_text(json.dumps(route, ensure_ascii=False, indent=2), encoding='utf-8')
  temp.replace(ROUTE_FILE)
