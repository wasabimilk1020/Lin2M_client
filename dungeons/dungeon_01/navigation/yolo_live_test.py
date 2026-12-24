import time
from pathlib import Path
from ..paths import RUNS

import cv2
import numpy as np
import pyautogui
from ultralytics import YOLO

from waypoint_navigation.c01_route import Cancelled, WindowsKeys
from waypoint_navigation.debug_overlay import Overlay
from waypoint_navigation.settings import GAME_REGION

BASE = Path(__file__).resolve().parent
MODEL_PATH = RUNS / 'floor_pattern_v4' / 'weights' / 'best.pt'
if not MODEL_PATH.is_file():
  MODEL_PATH = RUNS / 'floor_pattern_v3' / 'weights' / 'best.pt'
SCAN_INTERVAL = 0.2


def live():
  model = YOLO(str(MODEL_PATH))
  keys = WindowsKeys()
  overlay = Overlay(GAME_REGION)

  try:
    print('게임 화면에서 직접 이동하세요. F12: 종료')
    if overlay.proc is None:
      raise RuntimeError('디버그 오버레이를 시작하지 못했습니다.')

    while True:
      keys.check()
      started = time.perf_counter()

      with overlay.hidden():
        image = pyautogui.screenshot(region=GAME_REGION)

      frame = cv2.resize(
        cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR),
        (1280, 720),
        interpolation=cv2.INTER_AREA
      )

      result = model.predict(
        source=frame,
        imgsz=512,
        conf=0.25,
        device=0,
        verbose=False
      )[0]

      boxes = []
      for x1, y1, x2, y2, confidence, class_id in result.boxes.data.cpu().tolist():
        x1, y1, x2, y2 = map(round, (x1, y1, x2, y2))
        cx, cy = round((x1 + x2) / 2), round((y1 + y2) / 2)
        name = result.names[int(class_id)]

        boxes.append({
          'rect': [x1, y1, x2, y2],
          'label': f'{name} {confidence:.0%}',
          'color': '#50e58a'
        })
        boxes.append({
          'rect': [cx - 4, cy - 4, cx + 4, cy + 4],
          'label': f'CENTER ({cx},{cy})',
          'color': '#ffcf48'
        })

      elapsed = time.perf_counter() - started
      inference_ms = result.speed['inference']
      detail = (f'{len(result.boxes)} found | '
                f'AI {inference_ms:.1f}ms | Scan {elapsed * 1000:.1f}ms')

      keys.check()
      overlay.show('YOLO FLOOR', detail, boxes)
      if overlay.proc is None:
        raise RuntimeError('디버그 오버레이가 중단되었습니다.')

      time.sleep(max(0, SCAN_INTERVAL - (time.perf_counter() - started)))

  except (Cancelled, KeyboardInterrupt):
    print('YOLO 테스트 종료')
  finally:
    overlay.close()


if __name__ == '__main__':
  live()
