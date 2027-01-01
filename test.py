import sys
import img_search_utils
import time
from button_func import *
import win32gui
from PIL import ImageGrab,ImageEnhance,Image,ImageOps,ImageFilter
import serial_comm

# x, y, width, height = 760, 640, 400, 100
# match_list = ["auto_hunting.png", "auto_organize.png", "auto_schedule.png"]
# success, match_data=img_search_utils.img_matchTemplate(match_list, x, y, width, height,confidence=0.8, find_all=True)
# print("match_result",match_data)


# time.sleep(2)
# serial_comm.startClick(656,405,0,0,0)
# result=img_search_utils.searchImg('confirm.png',beforeDelay=2, afterDelay=1, justChk=True, _region=(920,580,300,200))
# print(result)

# img_search_utils.preprocess_image("template_20261203_092141.png", "auto_hunting.png", )

# result=img_search_utils.find_hsv_center(724, 663, 29, 36, lower=(100, 138, 0), upper=(120, 224, 50), min_area=300)
# print(result)

# success, data = img_search_utils.searchImg('green_item_on.png', beforeDelay=1, afterDelay=1,justChk=True, _region=(1200,590,100,65))
# print(success, data)

# time.sleep(2)
# #총 13번이면 맨 아래에서 맨 위
# for i in range(2):
#     mouseWheel(10)
#     time.sleep(0.4)

# #실패 시 드래그 및 휠 조작
# time.sleep(1)
# dragValues={'fromStartX':1400, 'toStartX':1500,'fromStartY':360,'toStartY':400,'fromEndX':1400, 'toEndX':1500,'fromEndY':900,'toEndY':950}
# serial_comm.mouseDrag(dragValues)
# time.sleep(2)

# success_2, _ = img_search_utils.searchImg('clk_schedule_start.png',beforeDelay=0, afterDelay=0, justChk=True, _region=(1260,790,300,100))
# print(success_2)

# ===== 밝기 분석 결과 =====
# 영역: (1339, 527, 43, 41)
# 평균 밝기: 71.27

# ===== 함수 호출 코드 (기준값 예시: 110) =====
# check_brightness((1339, 527, 43, 41), threshold=110)

x, y, width, height = (1340, 530, 40, 35)
green_ranges = [((40, 70, 75), (85, 255, 255))]
gray_ranges = [((0, 0, 70), (179, 65, 200))]

success, data = img_search_utils.check_hsv_pixels(
  x, y, width, height, gray_ranges, min_pixels=1
)
print(success, data)


# full_inven.png= _region=(1175, 628, 455, 264)
# world_schedule_chk.png= _region=(1177, 648, 404, 222)