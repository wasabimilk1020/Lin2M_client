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

success, data = img_search_utils.searchImg('green_item_on.png', beforeDelay=1, afterDelay=1,justChk=True, _region=(1200,590,100,65))
print(success, data)
