# -*- coding: utf-8 -*-
import time
from pathlib import Path

if __package__:
  from . import dungeon_paths as data_paths
else:
  import dungeon_paths as data_paths

import cv2
import numpy as np

BASE_DIR = Path(__file__).resolve().parent
MAP_FILE = data_paths.MAPS / 'merged_map.png'

# 실제 화면의 지도 영역 (x, y, width, height)으로 수정
MAP_REGION = None
MAP_DELAY = 1.0
MATCH_THRESHOLD = 0.85


def find_character(current_map):
  hsv = cv2.cvtColor(current_map, cv2.COLOR_BGR2HSV)
  kernel = np.ones((3, 3), dtype=np.uint8)
  # 기존 실게임 검증값 210을 우선 사용. 밝기가 낮은 원형 표시만 제한적으로 재검사.
  for v, max_radius in ((210, 30), (190, 22)):
    mask = cv2.inRange(hsv, (5, 130, v), (35, 255, 255))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
      continue
    cnt = max(contours, key=cv2.contourArea)
    (cx, cy), radius = cv2.minEnclosingCircle(cnt)
    if 8 <= radius <= max_radius and cv2.contourArea(cnt) >= 100:
      if v != 210:
        print('캐릭터 표시 보조 검출: V={}'.format(v))
      return round(cx), round(cy)
  raise ValueError('캐릭터 위치 검출 실패 또는 표시 크기 범위 초과')


def find_map_offset(full_map, current_map, center):
  full_gray = cv2.cvtColor(full_map, cv2.COLOR_BGR2GRAY)
  current_gray = cv2.cvtColor(current_map, cv2.COLOR_BGR2GRAY)
  h, w = current_gray.shape
  fh, fw = full_gray.shape
  tw, th = 100, 80
  candidates = []

  # 캐릭터 주변을 제외하고 지형이 있는 여러 영역을 매칭
  for y in range(0, h - th + 1, th // 2):
    for x in range(0, w - tw + 1, tw // 2):
      cx, cy = center
      if x - 75 <= cx <= x + tw + 75 and y - 75 <= cy <= y + th + 75:
        continue

      template = current_gray[y:y+th, x:x+tw]
      if template.std() < 8:
        continue
      if th > fh or tw > fw:
        continue

      result = cv2.matchTemplate(
        full_gray, template, cv2.TM_CCOEFF_NORMED
      )
      _, score, _, loc = cv2.minMaxLoc(result)
      if score >= MATCH_THRESHOLD:
        candidates.append((loc[0] - x, loc[1] - y, score))

  if not candidates:
    raise ValueError('지도 매칭 실패')

  # 여러 템플릿에서 같은 이동량이 검출되는지 확인
  groups = []
  for dx, dy, score in candidates:
    group = [p for p in candidates
             if abs(p[0] - dx) <= 3 and abs(p[1] - dy) <= 3]
    groups.append(group)

  best = max(groups, key=lambda g: (len(g), sum(p[2] for p in g)))
  if len(best) < 2:
    raise ValueError('지도 매칭 결과 부족: 일치 영역 2개 미만')

  # 비슷한 수의 일치 영역이 다른 위치에도 있으면 이동 중단
  dx = round(float(np.median([p[0] for p in best])))
  dy = round(float(np.median([p[1] for p in best])))
  for group in groups:
    if len(group) >= len(best):
      gx, gy, _ = group[0]
      if abs(gx - dx) > 6 or abs(gy - dy) > 6:
        raise ValueError('지도 매칭 위치가 모호함')

  score = max(p[2] for p in best)
  return dx, dy, score, len(best)


def locate_character(full_map, current_map):
  cx, cy = find_character(current_map)
  dx, dy, score, matches = find_map_offset(full_map, current_map, (cx, cy))
  pos = (cx + dx, cy + dy)
  h, w = full_map.shape[:2]
  if not (0 <= pos[0] < w and 0 <= pos[1] < h):
    raise ValueError('캐릭터 좌표가 전체 지도 범위를 벗어남')

  print('캐릭터 좌표: {}, 매칭 점수: {:.3f}, 일치 영역: {}'.format(
    pos, score, matches
  ))
  return pos


def capture_position(full_map, filename):
  import pyautogui
  from serial_comm import keyboard, escKey

  keyboard('m')
  try:
    time.sleep(MAP_DELAY)
    screenshot = pyautogui.screenshot(region=MAP_REGION)
    current_map = cv2.cvtColor(np.array(screenshot), cv2.COLOR_RGB2BGR)
    if not cv2.imwrite(str(BASE_DIR / filename), current_map):
      raise IOError('지도 캡처 저장 실패')
    return locate_character(full_map, current_map)
  finally:
    escKey()
    time.sleep(MAP_DELAY)


