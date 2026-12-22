"""Local obstacle avoidance using projected screen-space platform masks."""
import math
from pathlib import Path

import cv2
import numpy as np

from .scan_timing import predict

MODEL_PATH = Path(__file__).resolve().parent / 'runs' / 'obstacle_v4' / 'weights' / 'best.pt'
if not MODEL_PATH.is_file():
  MODEL_PATH = Path(__file__).resolve().parent / 'runs' / 'obstacle_v3' / 'weights' / 'best.pt'
if not MODEL_PATH.is_file():
  MODEL_PATH = Path(__file__).resolve().parent / 'runs' / 'obstacle_v2' / 'weights' / 'best.pt'
CONFIDENCE = .30
LOOKAHEAD = 150
CLEARANCE = 25
DIRECTIONS = {'w': (0, 1), 'wd': (1, 1), 'd': (1, 0), 'sd': (1, -1),
              's': (0, -1), 'sa': (-1, -1), 'a': (-1, 0), 'wa': (-1, 1)}


def detect_obstacles(model, frame, device, timing=None):
  result = predict(model, timing, source=frame, imgsz=512, conf=CONFIDENCE,
                   device=device, verbose=False, retina_masks=True)
  mask = np.zeros(frame.shape[:2], np.uint8)
  boxes = []
  if result.masks is not None:
    for polygon, box in zip(result.masks.xy, result.boxes.data.cpu().tolist()):
      polygon = np.rint(polygon).astype(np.int32)
      if len(polygon) >= 3:
        cv2.fillPoly(mask, [polygon], 1)
        class_id = int(box[5])
        name = 'LEFT ROCK' if class_id == 1 else 'OBSTACLE'
        boxes.append({'rect': list(map(round, box[:4])),
                      'label': f'{name} {box[4]:.0%}', 'color': '#ff6060',
                      'class_id': class_id, 'confidence': float(box[4])})
  if mask.any():
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*CLEARANCE+1, 2*CLEARANCE+1))
    mask = cv2.dilate(mask, kernel)
  return mask, boxes


def direction_vector(key, forward_axis, right_axis):
  lateral, forward = DIRECTIONS[key]
  fx, fy = forward_axis
  rx, ry = right_axis
  x = forward*fx + lateral*rx
  y = forward*fy + lateral*ry
  length = math.hypot(x, y)
  return x/length, y/length


def ray_clearance(mask, origin, vector, distance=LOOKAHEAD):
  """Distance until the first blocked sample. Allow escape from overlap only
  if the ray leaves it within 24px and never enters it again."""
  h, w = mask.shape
  started_inside = bool(mask[round(origin[1]), round(origin[0])])
  escaped = not started_inside
  for step in range(4, distance+1, 4):
    x = round(origin[0] + vector[0]*step)
    y = round(origin[1] + vector[1]*step)
    if not (0 <= x < w and 0 <= y < h):
      return step-4
    if mask[y, x]:
      if escaped or step >= 24:
        return 0 if not escaped else step-4
    else:
      escaped = True
  return distance if escaped else 0


def avoid(key, target, mask, origin, forward_axis, right_axis, excluded=(), lookahead=LOOKAHEAD):
  """Keep a clear desired direction. Otherwise choose a short clear local
  detour toward the target. If none exists, return STOP for map recovery."""
  if not key or mask is None or not mask.any():
    return key if key not in excluded else ''
  wanted = direction_vector(key, forward_axis, right_axis)
  if key not in excluded and ray_clearance(mask, origin, wanted, lookahead) >= lookahead:
    return key
  if target is not None:
    dx, dy = target[0]-origin[0], target[1]-origin[1]
    length = math.hypot(dx, dy)
    aim = (dx/length, dy/length) if length else wanted
  else:
    aim = wanted
  options = []
  for candidate in DIRECTIONS:
    if candidate == key or candidate in excluded:
      continue
    vector = direction_vector(candidate, forward_axis, right_axis)
    clear = ray_clearance(mask, origin, vector, lookahead)
    if clear < lookahead:
      continue
    progress = sum(a*b for a, b in zip(vector, aim))
    # Sideways is preferred to retreat; a clear retreat is allowed if needed.
    alignment = sum(a*b for a, b in zip(vector, wanted))
    options.append((progress + .18*alignment, candidate))
  return max(options)[1] if options else ''
