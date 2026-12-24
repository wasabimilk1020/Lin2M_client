"""Keep serial input on the route thread while one scan runs at a time."""
import time
from concurrent.futures import ThreadPoolExecutor, wait

def drive_until_seen(seconds, slot, set_key, check, scan, *, scan_interval, max_scan_seconds, scan_delay=0.0):
  with ThreadPoolExecutor(max_workers=1) as worker:
    # start = next_scan = time.monotonic()
    start = time.monotonic()
    next_scan = start + scan_delay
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
          next_scan = now + scan_interval
          scan_limit = now + max_scan_seconds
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


def replay_until_seen(replay, scan, check, stop, *, scan_interval, scan_delay=0.0):
  """Run the recorded schedule unchanged until a scan confirms the target."""
  class TargetSeen(Exception):
    pass

  with ThreadPoolExecutor(max_workers=1) as worker:
    pending = None
    # next_scan = time.monotonic()
    next_scan = time.monotonic() + scan_delay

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
        next_scan = now + scan_interval

    try:
      late = replay(poll)
    except TargetSeen:
      return None, True
    finally:
      stop()
    if pending is not None:
      pending.result()
    return late, False
