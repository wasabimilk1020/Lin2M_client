# -*- coding: utf-8 -*-
import math
import time
from pathlib import Path

import cv2
import numpy as np

BASE_DIR = Path(__file__).resolve().parent
MAP_FILE = BASE_DIR / 'merged_map.png'

# 실제 화면의 지도 영역 (x, y, width, height)으로 수정
MAP_REGION = (880,400, 350, 250)
MOVE_KEY = 'd'
MOVE_MS = 3000
MAP_DELAY = 1.0
MOVE_SETTLE = 0.5
MATCH_THRESHOLD = 0.85


def find_character(current_map):
  hsv = cv2.cvtColor(current_map, cv2.COLOR_BGR2HSV)
  mask = cv2.inRange(hsv, (5, 130, 210), (35, 255, 255))
  kernel = np.ones((3, 3), dtype=np.uint8)
  mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
  contours, _ = cv2.findContours(
    mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
  )

  if not contours:
    raise ValueError('캐릭터 위치 검출 실패')

  cnt = max(contours, key=cv2.contourArea)
  (cx, cy), radius = cv2.minEnclosingCircle(cnt)
  if not (8 <= radius <= 30 and cv2.contourArea(cnt) >= 100):
    raise ValueError('캐릭터 표시 크기가 예상 범위를 벗어남')

  return round(cx), round(cy)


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


def main():
  if MAP_REGION is None:
    raise ValueError('파일 상단 MAP_REGION을 실제 지도 영역으로 지정하세요.')
  if MOVE_KEY not in ('w', 'a', 's', 'd') or MOVE_MS <= 0:
    raise ValueError('이동 키 또는 시간이 잘못되었습니다.')

  full_map = cv2.imread(str(MAP_FILE))
  if full_map is None:
    raise FileNotFoundError(str(MAP_FILE))

  from serial_comm import keyboard, close_serial

  print('자동 사냥/자동 탑승을 끄고 넓은 방에서 지도를 닫아 주세요.')
  print('5초 안에 게임 창을 활성화하세요.')
  time.sleep(5)

  try:
    before = capture_position(full_map, 'before_map.png')
    keyboard(MOVE_KEY, MOVE_MS)
    time.sleep(MOVE_SETTLE)
    after = capture_position(full_map, 'after_map.png')

    dx = after[0] - before[0]
    dy = after[1] - before[1]
    distance = math.hypot(dx, dy)
    speed = distance / (MOVE_MS / 1000.0)

    print('\n--- 측정 결과 ---')
    print('이동 키:', MOVE_KEY)
    print('입력 시간: {}ms'.format(MOVE_MS))
    print('이동 전:', before)
    print('이동 후:', after)
    print('X축 이동 거리:', dx)
    print('Y축 이동 거리:', dy)
    print('전체 이동 거리: {:.2f}px'.format(distance))
    print('초당 이동 거리: {:.2f}px/s'.format(speed))

    img = full_map.copy()
    cv2.arrowedLine(img, before, after, (0, 255, 0), 2)
    cv2.circle(img, before, 5, (255, 160, 0), -1)
    cv2.circle(img, after, 5, (0, 0, 255), -1)
    if not cv2.imwrite(str(BASE_DIR / 'movement_result.png'), img):
      raise IOError('측정 결과 이미지 저장 실패')
  finally:
    close_serial()


if __name__ == '__main__':
  main()
