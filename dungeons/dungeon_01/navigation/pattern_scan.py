"""Dungeon 01 corridor target selection and scan timing."""
from yolo_navigation.pattern_scan import drive_until_seen, replay_until_seen as replay_scan

from .yolo_r01_j01 import (
  MAX_SCAN_SECONDS, SCAN_INTERVAL, FLOOR_CENTER_SCANS, PLAYER_FOOT, center, choose_floor, project,
)


def scan_corridor(seconds, slot, set_key, check, observe, show, log, scan_delay=0.0):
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

  return drive_until_seen(seconds, slot, set_key, check, scan,
                          scan_interval=SCAN_INTERVAL, max_scan_seconds=MAX_SCAN_SECONDS, scan_delay=scan_delay)


def replay_until_seen(replay, scan, check, stop, scan_delay=0.0):
  return replay_scan(replay, scan, check, stop,
                     scan_interval=SCAN_INTERVAL, scan_delay=scan_delay)
