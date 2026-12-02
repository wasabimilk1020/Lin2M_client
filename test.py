import sys
import img_search_utils
import time
from button_func import *
import win32gui
from PIL import ImageGrab,ImageEnhance,Image,ImageOps,ImageFilter
import serial_comm

# x, y, width, height = 1255,315, 310, 310 #매칭 위치
# match_list=["gift_1.png","gift_2.png"]
# success, match_data=img_search_utils.img_matchTemplate(match_list, x, y, width, height,confidence=0.8, find_all=True)
# print("match_result",match_data)


# time.sleep(2)
# serial_comm.startClick(656,405,0,0,0)
# result=img_search_utils.searchImg('confirm.png',beforeDelay=2, afterDelay=1, justChk=True, _region=(920,580,300,200))
# print(result)

# img_search_utils.preprocess_image("temp.png", "auto_organize.png", )

time.sleep(2)
serial_comm.startClick(909,520,0,0,0)