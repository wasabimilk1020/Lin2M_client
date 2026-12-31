# -*- coding: utf-8 -*-
"""One window-only capture session per live route; legacy screen capture fallback."""
import ctypes
import queue
import threading
import time

from waypoint_navigation.capture_memory import memory_snapshot


POSITION_TOLERANCE = 2
SIZE_TOLERANCE = 3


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


def region_geometry(shape, bounds, region):
  name, crop = region_slice(shape, bounds, region)
  if crop is not None:
    return name, crop, (0, 0, 0, 0)

  height, width = shape[:2]
  x, y, w, h = region
  for name, (left, top, right, bottom) in bounds:
    if (right-left, bottom-top) != (width, height):
      continue
    if (abs(left-x) > POSITION_TOLERANCE or abs(top-y) > POSITION_TOLERANCE
        or abs(width-w) > SIZE_TOLERANCE or abs(height-h) > SIZE_TOLERANCE):
      continue
    crop = (slice(max(0,y-top), min(height,y+h-top)),
            slice(max(0,x-left), min(width,x+w-left)))
    padding = (max(0,left-x), max(0,top-y),
               max(0,x+w-right), max(0,y+h-bottom))
    return name, crop, padding
  return None, None, None


def region_frame(frame, crop, padding):
  frame = frame[crop]
  if any(padding):
    import numpy as np
    left, top, right, bottom = padding
    frame = np.pad(frame, ((top,bottom),(left,right),(0,0)), mode='edge')
  return frame if frame.flags.c_contiguous else frame.copy()


def pillow_frame(region, overlay):
  import cv2
  import numpy as np
  import pyautogui

  with overlay.hidden():
    image = pyautogui.screenshot(region=region)
  return cv2.resize(cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR), (1280, 720),
                    interpolation=cv2.INTER_AREA)


class YoloCapture:
  def __init__(self, region, hwnd=None):
    self.region = tuple(region)
    self.hwnd = hwnd
    self.started = False
    self.backend = 'pillow'
    self.control = None
    self.capture = None
    self.requested = threading.Event()
    self.closed = threading.Event()
    self.frames = queue.Queue(maxsize=1)
    self.lock = threading.Lock()
    self.info = {}

  def _fresh_frame(self, timeout):
    if self.closed.is_set():
      raise RuntimeError('WGC 캡처 세션 종료')
    self.requested.set()
    try:
      frame = self.frames.get(timeout=timeout)
    except queue.Empty as exc:
      raise RuntimeError(f'WGC 새 프레임 대기 시간 초과: {timeout:.2f}s') from exc
    finally:
      self.requested.clear()
    if isinstance(frame, Exception):
      raise frame
    return frame

  def _check_window(self):
    if (not self.win32gui.IsWindow(self.hwnd) or self.win32gui.IsIconic(self.hwnd)
        or self.win32gui.GetForegroundWindow() != self.hwnd):
      raise RuntimeError('YOLO 캡처 대상 게임 창이 비활성화됨')
    if self.win32gui.GetWindowRect(self.hwnd) != self.window_rect:
      raise RuntimeError('YOLO 캡처 대상 게임 창 위치 또는 크기 변경')

  def start(self):
    if self.started:
      return self.info
    self.started = True
    # A supplied handle must still be the active game window; never steer another window.
    import win32gui
    self.win32gui = win32gui
    self.hwnd = int(self.hwnd if self.hwnd is not None else win32gui.GetForegroundWindow())
    if not self.hwnd or not win32gui.IsWindow(self.hwnd):
      raise RuntimeError('YOLO 캡처 대상 게임 창 없음')
    self.window_rect = win32gui.GetWindowRect(self.hwnd)
    self._check_window()

    attempts = []
    retry_ms = 0.
    for attempt in range(1, 3):
      self._check_window()
      info = self._start_wgc()
      attempts.append(dict(info, attempt=attempt))
      if info['backend'] == 'wgc' or attempt == 2:
        break
      began = time.perf_counter()
      time.sleep(1.)
      retry_ms = (time.perf_counter()-began)*1000

    self.info = dict(info, attempt_count=len(attempts), wgc_attempts=attempts)
    self.info['startup_ms'] = round(sum(item['startup_ms'] for item in attempts)+retry_ms,1)
    self._check_window()
    return self.info

  def _start_wgc(self):
    # Keep callbacks and queued frames isolated from any previous failed session.
    self.requested = requested = threading.Event()
    self.closed = closed = threading.Event()
    self.frames = frames = queue.Queue(maxsize=1)
    memory_before = memory_snapshot()
    began = time.perf_counter()
    try:
      from windows_capture import WindowsCapture
      self.bounds = window_bounds(self.hwnd, self.win32gui)
      self.capture = capture = WindowsCapture(window_hwnd=self.hwnd, cursor_capture=False)

      @capture.event
      def on_frame_arrived(frame, capture_control):
        if not requested.is_set():
          return
        requested.clear()
        try:
          frames.put_nowait(frame.frame_buffer[:,:,:3].copy())
        except Exception as exc:
          frames.put_nowait(exc)
          capture_control.stop()

      @capture.event
      def on_closed():
        closed.set()

      self.control = capture.start_free_threaded()
      # Warm up before movement. Some drivers report a different first frame size.
      self._fresh_frame(3.)
      frame = self._fresh_frame(.75)
      self.shape = frame.shape
      name, self.crop, self.padding = region_geometry(frame.shape, self.bounds, self.region)
      if self.crop is None:
        raise RuntimeError(f'WGC GAME_REGION 불일치: {frame.shape}, {self.bounds}')
      if not frame[self.crop].any():
        raise RuntimeError('WGC 첫 게임 프레임이 검은 화면')
      self.backend = 'wgc'
      info = dict(backend=self.backend, hwnd=self.hwnd, crop=name,
                  shape=list(region_frame(frame,self.crop,self.padding).shape),
                  frame_shape=list(frame.shape), bounds=self.bounds,
                  padding=list(self.padding),
                  startup_ms=round((time.perf_counter()-began)*1000,1))
    except Exception as exc:
      failed_at = time.perf_counter()
      # Sample before releasing a partially initialized capture session.
      memory_after = memory_snapshot()
      cleanup_started = time.perf_counter()
      self.close()
      elapsed = failed_at-began + time.perf_counter()-cleanup_started
      info = dict(backend='pillow', hwnd=self.hwnd, reason=str(exc),
                  startup_ms=round(elapsed*1000,1))
    else:
      memory_after = memory_snapshot()

    info.update(memory_before=memory_before, memory_after=memory_after)
    return info

  def grab(self, overlay):
    # Preview callers that have not started a session retain the original capture.
    if self.started:
      self._check_window()
    if self.backend != 'wgc':
      return pillow_frame(self.region, overlay)

    # A worker may scan while the route thread controls movement. Never reuse old frames.
    with self.lock:
      frame = self._fresh_frame(.75)
      self._check_window()
      if frame.shape != self.shape:
        raise RuntimeError(f'WGC 프레임 크기 변경: {self.shape} -> {frame.shape}')
      frame = region_frame(frame,self.crop,self.padding)
      if frame.shape[:2] == (720,1280):
        return frame
      import cv2
      return cv2.resize(frame, (1280,720), interpolation=cv2.INTER_AREA)

  def close(self):
    self.requested.clear()
    control = self.control
    self.control = None
    self.backend = 'pillow'
    try:
      if control is not None:
        control.stop()
    finally:
      self.capture = None
