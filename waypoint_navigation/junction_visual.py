# -*- coding: utf-8 -*-
"""Visual alignment to a junction floor marker, independent of map correction."""
if __package__:
  from . import dungeon_paths as data_paths
else:
  import dungeon_paths as data_paths
import cv2
import numpy as np

REF_FILE = data_paths.REFS / 'junction_visual_refs' / 'floor.png'
# Crop coordinates; ellipse stays inside the user annotation and excludes UI.
REF_CENTER = (177, 105)
REF_AXES = (162, 85)
REF_ANGLE = 7
MAX_STEPS = 3
ALIGN_TOLERANCE = .15
MIN_INLIERS = 12


class FloorDetector:
  def __init__(self, sift, player_foot, forward_axis):
    self.sift = sift
    self.foot = np.float32(player_foot)
    self.forward = np.float32(forward_axis)
    self.right = np.float32((1., .48))
    self.matcher = cv2.BFMatcher(cv2.NORM_L2)
    ref_file = data_paths.REFS / 'junction_visual_refs' / REF_FILE.name
    image = cv2.imread(str(ref_file), cv2.IMREAD_GRAYSCALE)
    if image is None:
      raise IOError('바닥 문양 참조 이미지 없음: ' + str(ref_file))
    mask = np.zeros_like(image)
    cv2.ellipse(mask, REF_CENTER, REF_AXES, REF_ANGLE, 0, 360, 255, -1)
    kp, self.desc = sift.detectAndCompute(image, mask)
    if self.desc is None or len(kp) < MIN_INLIERS:
      raise RuntimeError('바닥 문양 참조 특징점 부족')
    self.pts = np.float32([k.pt for k in kp])
    self.mask = np.full((720, 1280), 255, np.uint8)
    # Avoid fixed UI; the player may occlude the target, so do not remove the center.
    for x1,y1,x2,y2 in ((0,0,1280,105),(0,105,235,212),(0,605,1280,720),
                         (0,212,80,605),(920,265,1280,535),(1005,125,1280,265),
                         (125,440,270,590)):
      self.mask[y1:y2,x1:x2] = 0

  def detect(self, frame):
    kp, desc = self.sift.detectAndCompute(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), self.mask)
    if desc is None or len(kp) < 2:
      return None
    unique = {}
    for pair in self.matcher.knnMatch(self.desc, desc, k=2):
      if len(pair) != 2:
        continue
      m,n = pair
      if m.distance < .78*n.distance:
        old = unique.get(m.trainIdx)
        if old is None or m.distance < old.distance:
          unique[m.trainIdx] = m
    matches = list(unique.values())
    if len(matches) < MIN_INLIERS:
      return None
    src = self.pts[[m.queryIdx for m in matches]]
    dst = np.float32([kp[m.trainIdx].pt for m in matches])
    mat, inliers = cv2.estimateAffine2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=3.5, maxIters=2500)
    if mat is None or inliers is None:
      return None
    keep = inliers.ravel().astype(bool)
    count = int(keep.sum())
    ratio = count / len(matches)
    if count < MIN_INLIERS or ratio < .35 or np.any(np.ptp(src[keep], axis=0) < (65,35)):
      return None
    linear = mat[:,:2]
    sv = np.linalg.svd(linear, compute_uv=False)
    if np.linalg.det(linear) <= 0 or sv.min() < .35 or sv.max() > 2.5 or sv.max()/sv.min() > 2.0:
      return None
    center = cv2.transform(np.float32([[REF_CENTER]]), mat)[0,0]
    # Transform ellipse boundary rather than use a bounding rectangle of the crop.
    theta = np.linspace(0, 2*np.pi, 36, endpoint=False)
    a = np.deg2rad(REF_ANGLE)
    rot = np.array([[np.cos(a),-np.sin(a)],[np.sin(a),np.cos(a)]])
    ring = (np.column_stack((REF_AXES[0]*np.cos(theta), REF_AXES[1]*np.sin(theta))).dot(rot.T)+REF_CENTER)
    ring = cv2.transform(np.float32([ring]), mat)[0]
    width = float(np.ptp(ring[:,0]))
    height = float(np.ptp(ring[:,1]))
    if not (100 <= width <= 700 and 45 <= height <= 450 and 120 <= center[0] <= 1160 and 105 <= center[1] <= 600):
      return None
    # J01 has the same fixed-north camera as the entrance. Express error in
    # projected W/D axes, not raw screen x/y. Scale only for tolerance.
    axes = np.column_stack((self.right/np.linalg.norm(self.right), self.forward/np.linalg.norm(self.forward)))
    lateral, forward = np.linalg.solve(axes, center-self.foot)/width
    x1,y1 = np.maximum(0, np.floor(ring.min(axis=0))).astype(int)
    x2,y2 = np.minimum((1279,719), np.ceil(ring.max(axis=0))).astype(int)
    return {'center':center.tolist(), 'width':width, 'counts':count, 'ratio':float(ratio),
            'lateral':float(lateral), 'forward':float(forward), 'points':dst[keep],
            'boxes':[{'rect':[int(x1),int(y1),int(x2),int(y2)], 'label':'FLOOR | {} pts'.format(count), 'color':'#60cfff'}]}


def command(result):
  lateral, forward = result['lateral'], result['forward']
  if abs(lateral) <= ALIGN_TOLERANCE and abs(forward) <= ALIGN_TOLERANCE:
    return None, 'centered'
  # J01 is an incoming W corridor. Do not backtrack on uncertain visual data.
  if forward < -ALIGN_TOLERANCE:
    return None, 'behind'
  # Only a small correction near the marker; far detections are not a target.
  if abs(lateral) > .9 or forward > 1.5:
    return None, 'too_far'
  key = ('w' if forward > ALIGN_TOLERANCE else '') + ('d' if lateral > ALIGN_TOLERANCE else ('a' if lateral < -ALIGN_TOLERANCE else ''))
  ms = 180 if max(abs(lateral), abs(forward)) < .30 else 300
  return (key, ms), 'move'


def align(observe, move, log):
  total_ms = 0
  previous = None
  previous_key = None
  for step in range(MAX_STEPS+1):
    result = observe()
    if result is None:
      return total_ms, 'not_found'
    action, reason = command(result)
    if action is None:
      return total_ms, reason
    if step == MAX_STEPS:
      return total_ms, 'limit'
    error = float(np.hypot(result['lateral'], result['forward']))
    if previous is not None and error >= previous-.025:
      return total_ms, 'no_progress'
    key, ms = action
    if previous_key and (('a' in previous_key and 'd' in key) or ('d' in previous_key and 'a' in key)):
      return total_ms, 'reversal'
    log({'event':'floor_move','target':'J01','step':step+1,'key':key,'ms':ms})
    move(key, ms)
    total_ms += ms
    previous, previous_key = error, key
  return total_ms, 'limit'
