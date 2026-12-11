import sys
import time
import numpy as np

from PIL import ImageGrab
from PyQt5.QtWidgets import QApplication, QDialog
from PyQt5.QtCore import Qt, QRect
from PyQt5.QtGui import QPainter, QPen, QColor


class BrightnessSelector(QDialog):
  def __init__(self):
    super().__init__()

    self.setWindowFlags(
      Qt.FramelessWindowHint |
      Qt.WindowStaysOnTopHint |
      Qt.Tool
    )
    self.setAttribute(Qt.WA_TranslucentBackground)
    self.setCursor(Qt.CrossCursor)

    # 주 모니터 전체 영역
    self.screen_rect = QApplication.primaryScreen().geometry()
    self.setGeometry(self.screen_rect)

    self.start = None
    self.end = None
    self.region = None

  def mousePressEvent(self, event):
    if event.button() == Qt.LeftButton:
      self.start = event.pos()
      self.end = event.pos()

  def mouseMoveEvent(self, event):
    if self.start is not None:
      self.end = event.pos()
      self.update()

  def mouseReleaseEvent(self, event):
    if event.button() == Qt.LeftButton and self.start is not None:
      rect = QRect(self.start, event.pos()).normalized()

      if rect.width() > 0 and rect.height() > 0:
        pos = self.mapToGlobal(rect.topLeft())

        self.region = (
          pos.x(),
          pos.y(),
          rect.width(),
          rect.height()
        )
        self.accept()

  def paintEvent(self, event):
    painter = QPainter(self)
    painter.fillRect(self.rect(), QColor(0, 0, 0, 1))

    if self.start is not None and self.end is not None:
      rect = QRect(self.start, self.end).normalized()

      painter.fillRect(rect, QColor(0, 150, 255, 35))
      painter.setPen(QPen(QColor(0, 150, 255), 2))
      painter.drawRect(rect)

  def keyPressEvent(self, event):
    if event.key() == Qt.Key_Escape:
      self.reject()



def select_brightness_region():
  selector = BrightnessSelector()

  if selector.exec_() != QDialog.Accepted:
    return None

  x, y, width, height = selector.region

  # 오버레이 제거 후 캡처
  time.sleep(0.2)

  img = ImageGrab.grab(
    bbox=(x, y, x + width, y + height)
  )
  gray = np.array(img.convert("L"))
  brightness = float(gray.mean())

  print("\n===== 밝기 분석 결과 =====")
  print(f"영역: {selector.region}")
  print(f"평균 밝기: {brightness:.2f}")

  print("\n===== 함수 호출 코드 (기준값 예시: 110) =====")
  print(f"check_brightness({selector.region}, threshold=110)")

  return selector.region, brightness


if __name__ == "__main__":
  app = QApplication.instance() or QApplication(sys.argv)

  print("3초 후 영역 선택 시작")
  time.sleep(3)

  select_brightness_region()
