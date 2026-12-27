# -*- coding: utf-8 -*-
"""Optional Windows debug overlay. No movement or image recognition here."""
import ctypes
import json
import math
import os
import queue
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path


def landmark_boxes(matrix, rects, counts, kind):
  """Project only verified reference regions; not semantic object bounds."""
  boxes = []
  for i, (x1, y1, x2, y2) in enumerate(rects):
    if not counts[i]:
      continue
    pts = [(matrix[0][0]*x+matrix[0][1]*y+matrix[0][2],
            matrix[1][0]*x+matrix[1][1]*y+matrix[1][2])
           for x, y in ((x1,y1), (x1,y2), (x2,y1), (x2,y2))]
    if not all(math.isfinite(v) for p in pts for v in p):
      continue
    left = max(0, math.floor(min(p[0] for p in pts)))
    top = max(0, math.floor(min(p[1] for p in pts)))
    right = min(1279, math.ceil(max(p[0] for p in pts)))
    bottom = min(719, math.ceil(max(p[1] for p in pts)))
    if right > left and bottom > top:
      boxes.append({'rect':[left,top,right,bottom],
                    'label':('{} {} | {} pts'.format(('LEFT','RIGHT')[i],kind,counts[i])),
                    'color':'#50e58a' if kind == 'PILLAR' else '#ffcf48'})
  return boxes


class Overlay:
  def __init__(self, region, enabled=True, *, capture_test=False):
    self.proc = None
    self.capture_excluded = False
    self.responses = queue.Queue()
    self.state = {'mode':'READY', 'detail':'', 'boxes':[]}
    if not enabled:
      return
    if os.name != 'nt':
      print('오버레이 비활성화: Windows 전용')
      return
    try:
      self.proc = subprocess.Popen([sys.executable, '-u', str(Path(__file__).resolve()),
                                    json.dumps(list(region))], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, universal_newlines=True,
                                   encoding='utf-8', creationflags=subprocess.CREATE_NO_WINDOW,
                                   env=dict(os.environ, PYTHONIOENCODING='utf-8'))
      threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
      reply = self.responses.get(timeout=5)
      if reply != 'READY':
        raise RuntimeError('오버레이 시작 실패: ' + reply)
      self.show('READY', 'Activate game window')
      if self.proc is None:
        return
      if capture_test:
        print('오버레이 캡처: 기존 숨김 방식')
        return
      # One-time setup before navigation; the child owns and renders the window.
      self._send({'op':'test_affinity'})
      reply = self.responses.get(timeout=5)
      if reply == 'TEST_AFFINITY_SET':
        self.capture_excluded = True
        print('오버레이 캡처 제외: 활성화')
      elif reply == 'TEST_AFFINITY_FAILED':
        print('오버레이 캡처 제외: 미지원 (기존 숨김 방식)')
      else:
        raise RuntimeError('오버레이 캡처 제외 응답 실패: ' + reply)
    except Exception as exc:
      self._disable(exc)

  def _read(self, proc):
    try:
      for line in proc.stdout:
        message = line.strip()
        if message.startswith('CAPTURE_DIAG:'):
          print(message, flush=True)
        else:
          self.responses.put(message)
    finally:
      self.responses.put('EOF')

  def _send(self, data):
    self.proc.stdin.write(json.dumps(data, ensure_ascii=True)+'\n')
    self.proc.stdin.flush()

  def _disable(self, exc):
    print('오버레이 비활성화:', type(exc).__name__, str(exc))
    self.close()

  def show(self, mode, detail='', boxes=None):
    self.state = {'mode':mode, 'detail':detail, 'boxes':boxes or []}
    if self.proc is not None:
      try:
        self._send(dict(self.state, op='show'))
      except Exception as exc:
        self._disable(exc)

  @contextmanager
  def hidden(self):
    if self.capture_excluded:
      yield
      return
    if self.proc is not None:
      try:
        self._send({'op':'hide'})
        reply = self.responses.get(timeout=1.5)
        if reply != 'HIDDEN':
          raise RuntimeError('오버레이 숨김 확인 실패: ' + reply)
      except Exception as exc:
        # Do not take screenshots with an unconfirmed overlay still alive.
        self._disable(exc)
    try:
      yield
    finally:
      if self.proc is not None:
        self.show(**self.state)

  def close(self):
    proc = self.proc
    if proc is None:
      return
    try:
      self._send({'op':'quit'})
      proc.wait(timeout=.5)
    except Exception:
      proc.terminate()
      try:
        proc.wait(timeout=1)
      except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=1)
    finally:
      # Preserve the process handle if termination could not be confirmed.
      if proc.poll() is not None:
        self.proc = None
        self.capture_excluded = False
        for stream in (proc.stdin, proc.stdout):
          try:
            stream.close()
          except OSError:
            pass


def test_capture_affinity(hwnd):
  # Called once at startup or by the standalone test, in the owning process.
  from ctypes import wintypes
  configured = False
  verified = False
  try:
    build = sys.getwindowsversion().build
    print(f'CAPTURE_DIAG: Windows build={build}', flush=True)
    if build < 19041:
      print('CAPTURE_DIAG: WDA_EXCLUDEFROMCAPTURE unsupported on this build', flush=True)
      return False
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    set_affinity = user32.SetWindowDisplayAffinity
    set_affinity.argtypes = (wintypes.HWND, wintypes.DWORD)
    set_affinity.restype = wintypes.BOOL
    get_affinity = user32.GetWindowDisplayAffinity
    get_affinity.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    get_affinity.restype = wintypes.BOOL
    ctypes.set_last_error(0)
    if not set_affinity(hwnd, 0x00000011):
      error = ctypes.get_last_error()
      print(f'CAPTURE_DIAG: SetWindowDisplayAffinity failed: WinError={error}', flush=True)
      return False
    configured = True
    print('CAPTURE_DIAG: SetWindowDisplayAffinity succeeded', flush=True)
    affinity = wintypes.DWORD()
    ctypes.set_last_error(0)
    if not get_affinity(hwnd, ctypes.byref(affinity)):
      error = ctypes.get_last_error()
      print(f'CAPTURE_DIAG: GetWindowDisplayAffinity failed: WinError={error}', flush=True)
      return False
    print(f'CAPTURE_DIAG: Affinity=0x{affinity.value:08x}', flush=True)
    verified = affinity.value == 0x00000011
    return verified
  except Exception as exc:
    print(f'CAPTURE_DIAG: Affinity test failed: {type(exc).__name__}: {exc}', flush=True)
    return False
  finally:
    if configured and not verified:
      try:
        ctypes.set_last_error(0)
        if not set_affinity(hwnd, 0):
          print(f'CAPTURE_DIAG: Affinity reset failed: WinError={ctypes.get_last_error()}', flush=True)
      except Exception as exc:
        print(f'CAPTURE_DIAG: Affinity reset failed: {type(exc).__name__}: {exc}', flush=True)


def run_window(region):
  # Tk is bundled with standard Windows CPython; not needed by recognition.
  import tkinter as tk
  user32 = ctypes.windll.user32
  try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
  except (AttributeError, OSError):
    user32.SetProcessDPIAware()
  from ctypes import wintypes
  user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
  user32.GetAncestor.restype = wintypes.HWND
  user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
  user32.GetWindowLongW.restype = ctypes.c_long
  user32.SetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_long)
  user32.SetWindowLongW.restype = ctypes.c_long
  user32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, wintypes.UINT)
  user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
  user32.IsWindowVisible.argtypes = (wintypes.HWND,)
  user32.IsWindowVisible.restype = wintypes.BOOL
  x, y, w, h = map(int, region)
  if w <= 0 or h <= 0:
    raise ValueError('Invalid GAME_REGION')
  clear = '#010203'
  root = tk.Tk()
  root.withdraw()
  root.overrideredirect(True)
  root.attributes('-topmost', True)
  root.attributes('-transparentcolor', clear)
  root.geometry('{}x{}+0+0'.format(w,h))
  canvas = tk.Canvas(root, bg=clear, highlightthickness=0, bd=0)
  canvas.pack(fill='both', expand=True)
  root.update_idletasks()
  hwnd = user32.GetAncestor(root.winfo_id(), 2)
  if not hwnd:
    raise RuntimeError('Cannot obtain overlay window')
  # WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
  bits = 0x80000 | 0x20 | 0x08000000 | 0x80
  user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd,-20) | bits)
  root.deiconify()
  root.update_idletasks()
  hwnd = user32.GetAncestor(root.winfo_id(), 2)
  user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd,-20) | bits)
  if user32.GetWindowLongW(hwnd,-20) & bits != bits:
    raise RuntimeError('Cannot configure click-through overlay')
  if not user32.SetWindowPos(hwnd, ctypes.c_void_p(-1), x,y,w,h, 0x0010 | 0x0020):
    raise RuntimeError('Cannot position overlay')
  user32.ShowWindow(hwnd, 0)
  sx, sy = w/1280.0, h/720.0
  inbox = queue.Queue()

  def reader():
    try:
      for line in sys.stdin:
        inbox.put(json.loads(line))
    finally:
      inbox.put({'op':'quit'})

  def render(data):
    canvas.delete('all')
    title = '{}  |  {}'.format(data['mode'], data['detail']).rstrip(' |')
    # Small HUD in the top center; does not intercept clicks.
    label = canvas.create_text(w/2, 12, anchor='n', text=title, fill='white', font=('Consolas', 12, 'bold'))
    a,b,c,d = canvas.bbox(label)
    bg = canvas.create_rectangle(a-8,b-4,c+8,d+4,fill='#20252c',outline='')
    canvas.tag_lower(bg,label)
    for box in data['boxes']:
      if 'polygon' in box:
        points = box['polygon']
        coords = [v for x,y in points+[points[0]] for v in (x*sx,y*sy)]
        canvas.create_line(*coords,fill=box['color'],width=2)
        continue
      a,b,c,d = box['rect']
      a,b,c,d = a*sx,b*sy,c*sx,d*sy
      color = box['color']
      canvas.create_rectangle(a,b,c,d,outline=color,width=2)
      tag = canvas.create_text(a+2,max(2,b-19),anchor='nw',text=box['label'],fill='#101010',font=('Consolas',10,'bold'))
      l,t,r,bot = canvas.bbox(tag)
      bg = canvas.create_rectangle(l-2,t-1,r+2,bot+1,fill=color,outline='')
      canvas.tag_lower(bg,tag)
    root.update_idletasks()
    user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE

  def poll():
    try:
      for _ in range(32):
        try:
          data = inbox.get_nowait()
        except queue.Empty:
          break
        if data['op'] == 'quit':
          root.destroy()
          return
        if data['op'] == 'hide':
          user32.ShowWindow(hwnd, 0)
          if user32.IsWindowVisible(hwnd):
            raise RuntimeError('Overlay is still visible')
          try:
            ctypes.windll.dwmapi.DwmFlush()
          except (AttributeError, OSError):
            pass
          time.sleep(.035)  # allow compositor to publish the hidden frame
          print('HIDDEN', flush=True)
        elif data['op'] == 'show':
          render(data)
        elif data['op'] == 'show_test':
          render(data)
          root.update_idletasks()
          if not user32.IsWindowVisible(hwnd):
            raise RuntimeError('Test overlay is not visible')
          print('TEST_SHOWN', flush=True)
        elif data['op'] == 'test_affinity':
          success = test_capture_affinity(hwnd)
          print(f'CAPTURE_DIAG: Window visible={bool(user32.IsWindowVisible(hwnd))}', flush=True)
          print('TEST_AFFINITY_SET' if success else 'TEST_AFFINITY_FAILED', flush=True)
      root.after(10,poll)
    except Exception as exc:
      print('ERROR: {}'.format(exc), flush=True)
      root.destroy()

  threading.Thread(target=reader, daemon=True).start()
  print('READY', flush=True)
  root.after(10,poll)
  root.mainloop()


def run_capture_test(region, output):
  # Run separately from navigation; never capture or save inside the overlay poll loop.
  import pyautogui
  from PIL import ImageGrab

  output.mkdir(parents=True, exist_ok=True)
  print('CAPTURE_DIAG: 3초 안에 게임 창을 활성화하세요.', flush=True)
  time.sleep(3)
  overlay = Overlay(region, capture_test=True)
  try:
    if overlay.proc is None:
      raise RuntimeError('테스트 오버레이 시작 실패')
    overlay._send({
      'op':'show_test', 'mode':'CAPTURE TEST', 'detail':'Visible overlay',
      'boxes':[{'rect':[180,160,460,360], 'label':'TEST BOX', 'color':'#f311db'}]
    })
    reply = overlay.responses.get(timeout=5)
    if reply != 'TEST_SHOWN':
      raise RuntimeError('테스트 오버레이 표시 실패: ' + reply)
    # The child keeps servicing Tk events while the parent waits and captures.
    time.sleep(.5)
    x,y,w,h = region
    raw = pyautogui.screenshot(region=region)
    raw.save(output/'overlay_capture_test.png')
    print(f'CAPTURE_DIAG: Default capture: {output/"overlay_capture_test.png"}', flush=True)
    layered = ImageGrab.grab(bbox=(x,y,x+w,y+h), include_layered_windows=True)
    layered.save(output/'overlay_capture_layered.png')
    print(f'CAPTURE_DIAG: Layered capture: {output/"overlay_capture_layered.png"}', flush=True)

    overlay._send({'op':'test_affinity'})
    reply = overlay.responses.get(timeout=5)
    if reply not in ('TEST_AFFINITY_SET', 'TEST_AFFINITY_FAILED'):
      raise RuntimeError('캡처 제외 API 응답 실패: ' + reply)
    print(f'CAPTURE_DIAG: Affinity verified={reply == "TEST_AFFINITY_SET"}', flush=True)
    time.sleep(.5)
    pyautogui.screenshot(region=region).save(output/'overlay_capture_affinity.png')
    print(f'CAPTURE_DIAG: After API attempt: {output/"overlay_capture_affinity.png"}', flush=True)
    ImageGrab.grab(bbox=(x,y,x+w,y+h), include_layered_windows=True).save(output/'overlay_capture_affinity_layered.png')
    print(f'CAPTURE_DIAG: After API attempt (layered): {output/"overlay_capture_affinity_layered.png"}', flush=True)
    with overlay.hidden():
      pyautogui.screenshot(region=region).save(output/'overlay_capture_hidden.png')
    print(f'CAPTURE_DIAG: Hidden reference: {output/"overlay_capture_hidden.png"}', flush=True)
  finally:
    overlay.close()


if __name__ == '__main__':
  try:
    if sys.argv[1] == '--capture-test':
      from waypoint_navigation.settings import GAME_REGION
      run_capture_test(GAME_REGION, Path(__file__).resolve().parent.parent/'debug')
    else:
      run_window(json.loads(sys.argv[1]))
  except Exception as exc:
    print('ERROR: {}'.format(exc), flush=True)
    sys.exit(1)
