"""Keep serial input on the route thread while one scan runs at a time."""
import time
from concurrent.futures import ThreadPoolExecutor, wait

from .yolo_r01_j01 import (
  MAX_SCAN_SECONDS, SCAN_INTERVAL, FLOOR_CENTER_SCANS, PLAYER_FOOT, center, choose_floor, project,
)


def drive_until_seen(seconds, slot, set_key, check, scan):
  with ThreadPoolExecutor(max_workers=1) as worker:
    start = next_scan = time.monotonic()
    end = start + seconds
    pending = None
    try:
      while True:
        check()
        now = time.monotonic()
        if now >= end:
          break
        key, remaining = slot(now - start)
        boundary = now + remaining
        set_key(key)
        if pending is not None and pending.done():
          result = pending.result()
          if result is not None:
            return result
          pending = None
        now = time.monotonic()
        if now >= end:
          break
        if pending is None and now >= next_scan:
          pending = worker.submit(scan, key)
          next_scan = now + SCAN_INTERVAL
          scan_limit = now + MAX_SCAN_SECONDS
        delay = max(0., min(.03, end - now, boundary - now))
        if pending is None:
          time.sleep(min(delay, next_scan - now))
        else:
          if now >= scan_limit:
            raise RuntimeError('이동 중 YOLO 스캔 지연')
          wait([pending], timeout=delay)
    finally:
      set_key('')
    # Finish a scan spanning the deadline with the keys already released.
    return pending.result() if pending is not None else None


def scan_corridor(seconds, slot, set_key, check, observe, show, log):
  previous = None
  seen = 0

  def scan(key):
    nonlocal previous, seen
    frame, floors, elapsed = observe()
    # Both corridors lead right. Exclude the marker underfoot at departure.
    ahead = [b for b in floors if project(center(b))[1] > 0 and
             (previous is not None or b[0] > PLAYER_FOOT[0])]
    box = choose_floor(ahead, previous)
    previous = center(box) if box is not None else None
    seen = seen + 1 if box is not None else 0
    show(frame, floors, box, 'CORRIDOR', key, elapsed)
    log('corridor_scan', key=key, floors=len(floors), target=previous, seen=seen)
    return box if seen >= FLOOR_CENTER_SCANS else None

  return drive_until_seen(seconds, slot, set_key, check, scan)


def replay_until_seen(replay, scan, check, stop):
  """Run the recorded schedule unchanged until a scan confirms the target."""
  class TargetSeen(Exception):
    pass

  with ThreadPoolExecutor(max_workers=1) as worker:
    pending = None
    next_scan = time.monotonic()

    def poll():
      nonlocal pending, next_scan
      check()
      if pending is not None and pending.done():
        result = pending.result()
        pending = None
        if result is not None:
          raise TargetSeen
      now = time.monotonic()
      if pending is None and now >= next_scan:
        pending = worker.submit(scan)
        next_scan = now + SCAN_INTERVAL

    try:
      late = replay(poll)
    except TargetSeen:
      return None, True
    finally:
      stop()
    if pending is not None:
      pending.result()
    return late, False
