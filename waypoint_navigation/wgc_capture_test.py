# -*- coding: utf-8 -*-
"""Standalone window-only capture test; no game movement or YOLO inference."""
import argparse
import ctypes
import os
import queue
import statistics
import threading
import time
from datetime import datetime
from pathlib import Path

from waypoint_navigation.debug_overlay import Overlay
from waypoint_navigation.settings import GAME_REGION

MARKER = '#f311db'


def window_bounds(hwnd, win32gui):
  from ctypes import wintypes

  left, top, right, bottom = win32gui.GetClientRect(hwnd)
  client = (*win32gui.ClientToScreen(hwnd, (left, top)),
            *win32gui.ClientToScreen(hwnd, (right, bottom)))
  bounds = [('client', client)]
  rect = wintypes.RECT()
  get_attribute = ctypes.windll.dwmapi.DwmGetWindowAttribute
  get_attribute.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
  get_attribute.restype = ctypes.c_long
  if get_attribute(hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)) == 0:
    bounds.insert(0, ('dwm', (rect.left, rect.top, rect.right, rect.bottom)))
  bounds.append(('window', win32gui.GetWindowRect(hwnd)))
  return bounds


def region_slice(shape, bounds, region):
  height, width = shape[:2]
  x, y, w, h = region
  for name, (left, top, right, bottom) in bounds:
    if (right-left, bottom-top) != (width, height):
      continue
    if left <= x and top <= y and x+w <= right and y+h <= bottom:
      return name, (slice(y-top, y-top+h), slice(x-left, x-left+w))
  return None, None


def print_timing(label, timings):
  ordered = sorted(timings)
  p95 = ordered[max(0, (len(ordered)*95+99)//100-1)]
  print(f'WGC_DIAG: {label}: n={len(ordered)}, '
        f'avg={statistics.mean(ordered):.1f}ms, median={statistics.median(ordered):.1f}ms, '
        f'p95={p95:.1f}ms, max={ordered[-1]:.1f}ms', flush=True)


def count_marker(image):
  # BGR, count the test box color (with small rounding tolerance).
  import numpy as np
  return int(np.count_nonzero(
    (abs(image[:,:,0].astype('int16')-219) <= 8) &
    (abs(image[:,:,1].astype('int16')-17) <= 8) &
    (abs(image[:,:,2].astype('int16')-243) <= 8)
  ))


def save_image(image, path):
  from PIL import Image
  Image.fromarray(image[:,:,::-1]).save(path)
  print(f'WGC_DIAG: {path}', flush=True)


def capture_wgc(hwnd, bounds, region, samples, output):
  from windows_capture import WindowsCapture

  # Do not request optional border or secondary-window flags on older Windows.
  capture = WindowsCapture(window_hwnd=hwnd, cursor_capture=False)
  requested = threading.Event()
  closed = threading.Event()
  frames = queue.Queue(maxsize=1)

  @capture.event
  def on_frame_arrived(frame, capture_control):
    if not requested.is_set():
      return
    requested.clear()
    try:
      # Own a copy before the native mapped frame goes out of scope.
      frames.put_nowait(frame.frame_buffer[:,:,:3].copy())
    except Exception as exc:
      frames.put_nowait(exc)
      capture_control.stop()

  @capture.event
  def on_closed():
    closed.set()

  def grab():
    if closed.is_set():
      raise RuntimeError('WGC 게임 창이 닫혔습니다.')
    start = time.perf_counter()
    requested.set()
    try:
      frame = frames.get(timeout=3)
    except queue.Empty as exc:
      raise RuntimeError('WGC 새 프레임 대기 시간 초과 (3초)') from exc
    if isinstance(frame, Exception):
      raise frame
    name, crop = region_slice(frame.shape, bounds, region)
    image = frame[crop].copy() if crop is not None else frame
    elapsed = (time.perf_counter()-start)*1000
    return frame, image, name, elapsed

  start = time.perf_counter()
  control = capture.start_free_threaded()
  try:
    grab()  # Warm up; exclude session startup from steady-state timing.
    print(f'WGC_DIAG: Session + first frame={(time.perf_counter()-start)*1000:.1f}ms', flush=True)
    timings = []
    for i in range(samples):
      # Simulate a short gap between recognitions; not counted in capture time.
      time.sleep(.1)
      frame, image, name, elapsed = grab()
      timings.append(elapsed)
      if i == 0:
        print(f'WGC_DIAG: Window shape={frame.shape}, crop={name}, result shape={image.shape}', flush=True)
        save_image(frame, output/'wgc_window.png')
        if name is not None:
          save_image(image, output/'wgc_region.png')
          print(f'WGC_DIAG: WGC marker pixels={count_marker(image)}', flush=True)
        else:
          print('WGC_DIAG: GAME_REGION crop unavailable; inspect full window image.', flush=True)
      elif (name, image.shape) != first_geometry:
        raise RuntimeError('WGC 캡처 크기 또는 창 좌표가 테스트 중 바뀌었습니다.')
      if i == 0:
        first_geometry = (name, image.shape)
    print_timing('WGC fresh frame + copy/crop', timings)
  finally:
    requested.clear()
    control.stop()


def run_test(samples):
  if os.name != 'nt':
    raise RuntimeError('Windows 전용 테스트입니다.')

  # Set physical pixel coordinates before importing screenshot or GUI libraries.
  try:
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
  except (AttributeError, OSError):
    ctypes.windll.user32.SetProcessDPIAware()

  import win32gui
  import numpy as np
  import pyautogui
  from windows_capture import WindowsCapture

  print('WGC_DIAG: 5초 안에 게임 창을 활성화하세요. 던전 이동은 하지 않습니다.', flush=True)
  time.sleep(5)
  hwnd = win32gui.GetForegroundWindow()
  if not hwnd or win32gui.IsIconic(hwnd):
    raise RuntimeError('활성 게임 창을 찾지 못했습니다.')
  bounds = window_bounds(hwnd, win32gui)
  print(f'WGC_DIAG: HWND={hwnd:#x}, title={win32gui.GetWindowText(hwnd)!r}', flush=True)
  print(f'WGC_DIAG: GAME_REGION={GAME_REGION}, bounds={bounds}', flush=True)
  x, y, w, h = GAME_REGION
  if not any(l <= x and t <= y and x+w <= r and y+h <= b for _, (l,t,r,b) in bounds):
    raise RuntimeError('활성 창이 GAME_REGION을 포함하지 않습니다. 게임 창과 해상도를 확인하세요.')

  output = Path(__file__).resolve().parent.parent/'debug'/('wgc_test_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
  output.mkdir(parents=True, exist_ok=False)
  overlay = Overlay(GAME_REGION)
  try:
    if overlay.proc is None:
      raise RuntimeError('테스트 오버레이 시작 실패')
    overlay._send({
      'op':'show_test', 'mode':'WGC TEST', 'detail':'Keep visible in Parsec',
      'boxes':[{'rect':[180,160,460,360], 'label':'TEST BOX', 'color':MARKER}]
    })
    if overlay.responses.get(timeout=5) != 'TEST_SHOWN':
      raise RuntimeError('테스트 오버레이 표시 실패')
    time.sleep(.5)
    visible = np.array(pyautogui.screenshot(region=GAME_REGION))[:,:,::-1].copy()
    save_image(visible, output/'pillow_visible.png')
    print(f'WGC_DIAG: Pillow visible marker pixels={count_marker(visible)}', flush=True)

    # No capture exclusion API and no hiding during the WGC session.
    print('WGC_DIAG: Parsec에서 분홍색 TEST BOX가 계속 보이는지 확인하세요.', flush=True)
    capture_wgc(hwnd, bounds, GAME_REGION, samples, output)

    # Measure the existing capture itself without the overlay hide/show overhead.
    timings = []
    with overlay.hidden():
      for i in range(min(samples, 20)):
        start = time.perf_counter()
        image = np.array(pyautogui.screenshot(region=GAME_REGION))[:,:,::-1].copy()
        timings.append((time.perf_counter()-start)*1000)
        if i == 0:
          save_image(image, output/'pillow_hidden.png')
          print(f'WGC_DIAG: Pillow hidden marker pixels={count_marker(image)}', flush=True)
        time.sleep(.1)
    print_timing('Pillow hidden + copy', timings)
    print(f'WGC_DIAG: Done. {output}', flush=True)
  finally:
    overlay.close()


if __name__ == '__main__':
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument('--samples', type=int, default=40, choices=range(1,1001), metavar='1-1000')
  args = parser.parse_args()
  run_test(args.samples)
