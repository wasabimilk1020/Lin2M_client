import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import pyautogui
from ultralytics import YOLO

from waypoint_navigation.c01_route import Cancelled, WindowsKeys
from waypoint_navigation.debug_overlay import Overlay
from waypoint_navigation.settings import GAME_REGION

BASE = Path(__file__).resolve().parent
MODEL_PATH = BASE / 'runs' / 'walkable_v1' / 'weights' / 'best.pt'
SCAN_INTERVAL = 0.2
ROI = np.array([(35,105),(120,105),(120,66),(220,66),(220,48),(435,48),
                (435,270),(600,270),(600,300),(35,300)], dtype=np.int32) * 2
ROI_MASK = np.zeros((720,1280), dtype=np.uint8)
cv2.fillPoly(ROI_MASK, [ROI], 255)


def get_walkable_mask(result):
  mask = np.zeros_like(ROI_MASK)
  if result.masks is None:
    return mask

  for raw in result.masks.data.cpu().numpy():
    part = (raw > 0.5).astype(np.uint8) * 255
    if part.shape != mask.shape:
      part = cv2.resize(part, (1280,720), interpolation=cv2.INTER_NEAREST)
    mask = cv2.bitwise_or(mask, part)
  return cv2.bitwise_and(mask, ROI_MASK)


def mask_boxes(mask):
  contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
  boxes = [{'polygon': ROI.tolist(), 'color': '#777777'}]
  for contour in contours:
    if cv2.contourArea(contour) < 100:
      continue
    points = cv2.approxPolyDP(contour, 2.0, True).reshape(-1, 2)
    if len(points) >= 3:
      boxes.append({'polygon': points.tolist(), 'color': '#50e58a'})
  return boxes


def save_debug(frame, mask):
  directory = BASE / 'walkable_debug'
  directory.mkdir(exist_ok=True)
  stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
  tinted = frame.copy()
  tinted[mask > 0] = (60,210,90)
  preview = cv2.addWeighted(frame, 0.65, tinted, 0.35, 0)
  cv2.polylines(preview, [ROI], True, (140,140,140), 1)
  for suffix, image in [('raw.jpg',frame),('mask.png',mask),('preview.jpg',preview)]:
    ok, encoded = cv2.imencode('.png' if suffix.endswith('.png') else '.jpg', image)
    if not ok:
      raise RuntimeError(f'이미지 인코딩 실패: {suffix}')
    encoded.tofile(str(directory / f'{stamp}_{suffix}'))
  print('마스크 저장:', stamp)


def live():
  if not MODEL_PATH.is_file():
    raise FileNotFoundError(MODEL_PATH)
  model = YOLO(str(MODEL_PATH))
  if model.task != 'segment':
    raise ValueError('Segmentation 모델이 아닙니다.')
  keys = WindowsKeys()
  overlay = Overlay(GAME_REGION)
  saved_key = False

  try:
    print('직접 이동하세요. F8: 마스크 저장 / F12: 종료')
    if overlay.proc is None:
      raise RuntimeError('디버그 오버레이를 시작하지 못했습니다.')

    while True:
      keys.check()
      started = time.perf_counter()
      with overlay.hidden():
        image = pyautogui.screenshot(region=GAME_REGION)
      frame = cv2.resize(cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR),
                         (1280,720), interpolation=cv2.INTER_AREA)
      result = model.predict(source=frame, imgsz=512, conf=0.25, device=0,
                             retina_masks=True, verbose=False)[0]
      mask = get_walkable_mask(result)
      boxes = mask_boxes(mask)
      coverage = cv2.countNonZero(mask) / cv2.countNonZero(ROI_MASK)
      elapsed = (time.perf_counter() - started) * 1000
      detail = (f'Area {coverage:.0%} | AI {result.speed["inference"]:.1f}ms | '
                f'Scan {elapsed:.1f}ms')
      keys.check()
      overlay.show('YOLO WALKABLE V1', detail, boxes)
      if overlay.proc is None:
        raise RuntimeError('디버그 오버레이가 중단되었습니다.')

      save_pressed = keys.down(0x77)
      if save_pressed and not saved_key:
        save_debug(frame, mask)
      saved_key = save_pressed
      time.sleep(max(0, SCAN_INTERVAL - (time.perf_counter() - started)))

  except (Cancelled, KeyboardInterrupt):
    print('YOLO 테스트 종료')
  finally:
    overlay.close()


if __name__ == '__main__':
  live()
