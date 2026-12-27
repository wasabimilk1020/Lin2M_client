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
  def __init__(self, region, enabled=True):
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
      if reply not in ('READY', 'READY_EXCLUDED'):
        raise RuntimeError('오버레이 시작 실패: ' + reply)
      self.capture_excluded = reply == 'READY_EXCLUDED'
      print('오버레이 캡처 제외:', '활성화' if self.capture_excluded else '미지원 (기존 숨김 방식)')
      self.show('READY', 'Activate game window')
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
    print('오버레이 비활성화:', exc)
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
        for stream in (proc.stdin, proc.stdout):
          try:
            stream.close()
          except OSError:
            pass


def enable_capture_exclusion(user32, hwnd, root, canvas, region):
  # WDA_EXCLUDEFROMCAPTURE is supported from Windows 10 version 2004.
  def diagnostic(message):
    print('CAPTURE_DIAG: '+message, flush=True)

  build = sys.getwindowsversion().build
  diagnostic(f'Windows build={build}')
  if build < 19041:
    diagnostic('Unsupported Windows build')
    return False
  from ctypes import wintypes
  try:
    set_affinity = user32.SetWindowDisplayAffinity
    set_affinity.argtypes = (wintypes.HWND, wintypes.DWORD)
    set_affinity.restype = wintypes.BOOL
    get_affinity = user32.GetWindowDisplayAffinity
    get_affinity.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    get_affinity.restype = wintypes.BOOL
  except AttributeError as exc:
    diagnostic(f'API unavailable: {exc}')
    return False

  excluded = False
  marker = None
  try:
    import pyautogui
    x, y, w, h = region
    cx, cy = w//2, h//2
    color = (243, 17, 219)
    marker = canvas.create_rectangle(cx-8,cy-8,cx+8,cy+8,fill='#f311db',outline='')
    root.update_idletasks()

    def sample():
      ctypes.windll.dwmapi.DwmFlush()
      time.sleep(.035)
      image = pyautogui.screenshot(region=(x+cx-4,y+cy-4,8,8)).convert('RGB')
      return set(image.getdata())

    user32.ShowWindow(hwnd, 4)
    # Check the actual capture path before and after exclusion.
    before = sample()
    diagnostic(f'Before exclusion: marker={color in before}, colors={len(before)}, sample={sorted(before)[:5]}')
    if before != {color}:
      # Confirm the marker is actually rendered using a layered-window capture.
      from PIL import ImageGrab
      layered = ImageGrab.grab(bbox=(x+cx-4,y+cy-4,x+cx+4,y+cy+4),
                               include_layered_windows=True).convert('RGB')
      visible = set(layered.getdata()) == {color}
      diagnostic(f'Layered capture marker visible={visible}')
      if visible and color not in before:
        output = Path(__file__).resolve().parent.parent / 'debug' / 'overlay_capture_test.png'
        output.parent.mkdir(parents=True, exist_ok=True)
        pyautogui.screenshot(region=region).save(output)
        diagnostic(f'Raw capture with overlay visible: {output}')
        diagnostic('Default screenshot omits the layered overlay; keeping existing hide mode until raw image is checked')
      else:
        diagnostic('Initial marker verification inconclusive')
      return False
    affinity = wintypes.DWORD()
    if not set_affinity(hwnd, 0x00000011):
      diagnostic(f'SetWindowDisplayAffinity failed: WinError={ctypes.windll.kernel32.GetLastError()}')
      return False
    diagnostic('SetWindowDisplayAffinity succeeded')
    if not get_affinity(hwnd, ctypes.byref(affinity)):
      diagnostic(f'GetWindowDisplayAffinity failed: WinError={ctypes.windll.kernel32.GetLastError()}')
      return False
    diagnostic(f'Affinity=0x{affinity.value:08x}')
    if affinity.value != 0x00000011:
      return False
    pixels = sample()
    excluded = color not in pixels and pixels != {(0,0,0)}
    diagnostic(f'After exclusion: marker={color in pixels}, colors={len(pixels)}, sample={sorted(pixels)[:5]}, excluded={excluded}')
    return excluded
  except Exception as exc:
    diagnostic(f'Exception: {type(exc).__name__}: {exc}')
    return False
  finally:
    user32.ShowWindow(hwnd, 0)
    if not excluded:
      set_affinity(hwnd, 0)
    if marker is not None:
      canvas.delete(marker)
      root.update_idletasks()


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
  capture_excluded = enable_capture_exclusion(user32, hwnd, root, canvas, (x,y,w,h))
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
      root.after(10,poll)
    except Exception as exc:
      print('ERROR: {}'.format(exc), flush=True)
      root.destroy()

  threading.Thread(target=reader, daemon=True).start()
  print('READY_EXCLUDED' if capture_excluded else 'READY', flush=True)
  root.after(10,poll)
  root.mainloop()


if __name__ == '__main__':
  try:
    run_window(json.loads(sys.argv[1]))
  except Exception as exc:
    print('ERROR: {}'.format(exc), flush=True)
    sys.exit(1)
