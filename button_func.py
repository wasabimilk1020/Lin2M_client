import time
import img_search_utils
import serial_comm
from serial_comm import *
import re
import check_hunting
from waking_from_sleep import *
from go_to_sleep import *
import win32gui
import win32con
from log_context import trace_step, log_event
from waypoint_navigation.waypoint_click_route import live
import random
from datetime import datetime

@trace_step
def start_attack():
  x, y, width, height = (1340, 530, 40, 35)
  green_ranges = [((40, 70, 75), (85, 255, 255))]

  for i in range(5):
    success, _ = img_search_utils.check_hsv_pixels(
      x, y, width, height, green_ranges, min_pixels=80
    )

    log_event("start_attack", "STATE", "ACTIVE" if success else "INACTIVE",
              attempt=i+1, max_attempts=5)
    if success:
      return True, "공격 활성화 성공"

    if i < 4:
      keyboard('f')
      time.sleep(1)

  return False, "공격 활성화 실패"

@trace_step
def stop_attack():
  x, y, width, height = (1340, 530, 40, 35)
  green_ranges = [((40, 70, 75), (85, 255, 255))]

  for i in range(5):
    success, _ = img_search_utils.check_hsv_pixels(
      x, y, width, height, green_ranges, min_pixels=80
    )

    log_event("stop_attack", "STATE", "ACTIVE" if success else "INACTIVE",
              attempt=i+1, max_attempts=5)
    if not success:
      return True, "공격 비활성화 성공"

    if i < 4:
      schedule, data = img_search_utils.img_matchTemplate(
        ["schedule.png"],
        1239, 428, 243, 237,
        confidence=0.8,
        chk_cnt=1,
        gray=True
      )

      log_event("stop_attack", "METHOD", "SCHEDULE" if schedule else "AUTO_HUNTING",
                attempt=i+1)
      if schedule:
        _, _, (sx, sy) = data
        randClick(sx, sy, 43, 37, 0)
      else:
        keyboard('f')

      time.sleep(1)

  return False, "공격 비활성화 실패"

#data=[1142, 375, 10, 10, 0.0]=[x,y,xRange,yRange,delay]
@trace_step
def statusChk(sio, data, btn_name, character_name, handle):
  success, hunting_status = check_hunting.checkHunting()

  if success:
    sio.emit("logEvent", [f"{hunting_status} 완료", character_name, 2])
    return True, {"action": "status", "message": hunting_status}

  success, message = wake_and_recover(2, hunting_found=False)

  if not success:
    return False, message if isinstance(message, dict) else {"message": message}

  return True, {"action": "sleep", "message": message}

@trace_step
def normalHunting(sio, data,btn_name, character_name, handle):
  coord=data
  flag=data[4]
  name=character_name

  if flag==1:
    keyboard('7') #귀환
    for i in range(2):
      success, _ = img_search_utils.searchImg('eventObj.png',beforeDelay=2, afterDelay=10, _region=(269, 166, 310, 225)) 
      if not success:
        if i==1:
          return False, {"message": "동상 클릭 실패"}
        randMove(415,370,50,100,1)
        amount=random_position(8,7)
        mouseWheel(amount)
      else:
        success, _=img_search_utils.searchImg('confirm.png',beforeDelay=2, afterDelay=1, _region=(920,580,300,200))
        if not success:
          return False, {"message": "동상 확인 실패"}
        break

  keyboard('v')

  img_search_utils.searchImg('stop_schedule.png',beforeDelay=0.5, afterDelay=0, chkCnt=2, _region=(1260,790,300,100))
  img_search_utils.searchImg('schedule_reset.png',beforeDelay=0, afterDelay=0, chkCnt=2, _region=(983, 725, 256, 221))

  success_1, _ = img_search_utils.searchImg('memory_place.png',beforeDelay=0, afterDelay=1, _region=(320,400,200,150)) #기억장소 메뉴 클릭
  if not success_1:
    return False, {"message": "기억장소 메뉴 실패"}
  #아래 장소 클릭 자체가 안된건지 plus.png를 못찻은 건지 몰라도 가끔 "시간충전 좌표 못찹음"이 나오네
  randClick(660,345,10,10,1)  #장소 클릭

  success, result_coord = img_search_utils.searchImg('plus.png',beforeDelay=0, afterDelay=0, justChk=True, _region=(1450,340,200,100)) #시간충전 좌표
 
  if success:
    for i in range(7):
      randClick(result_coord[0], result_coord[1], 0, 0, 0.3)
  else:
    return False, {"message": "시간충전 좌표 못찾음"}

  #정비 할게 있는것과 없는 것 구분할 수 있으면 portion을 하고 안하고 결정 할 수 있을텐데..대부분 "아아템삭제" 후 하기 때문에 괜찮긴 한데....
  success, _ = img_search_utils.check_brightness((1370, 825, 91, 22), threshold=110)  #스케쥴 시작 클릭
  if success: #성공 시 절전모드 키 입력 받을 수 있는 상태 체크
    img_search_utils.searchImg(
      'chk.png', beforeDelay=0, afterDelay=0,
      chkCnt=30, justChk=True,
      _region=(498, 710, 223, 226)
    )
  else:
    #여기에 실패 시 어떤 복구 루틴을 넣을까...
    return False, {"message": "스케쥴 시작 실패", "retry": True}
    
  img_search_utils.caputure_image(name, 387, 258, sio) #name, x, y, sio
  
  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def postBox(sio, data,btn_name, character_name, handle):
  success, _ = img_search_utils.searchImg(
    'chk.png', beforeDelay=0, afterDelay=3,
    justChk=True, chkCnt=10,
    _region=(498, 710, 223, 226)
  )

  keyboard(',')
  
  success, _ = img_search_utils.searchImg('allAccept.png',beforeDelay=1, afterDelay=3)
  if not success:  
    return False, {"message": "우편 모두받기 실패"}

  img_search_utils.searchImg('confirm.png',beforeDelay=0, afterDelay=1.5, _region=(920,580,300,200))

  escKey()  #우편 나가기
  
  return True, {"action": "sleep", "message": "message:None"}

#---------던전---------#
def dungeon_base_name(btn_name):
  match = re.fullmatch(r"(격전의섬|파괴된성채|여명의사원)[0-9]+레벨", btn_name)
  if match:
    return match.group(1)

  match = re.fullmatch(r"(크루마|안타라스|상아탑)[0-9]+층", btn_name)
  if match:
    name = match.group(1)
    return "크루마탑" if name == "크루마" else name

  return btn_name


@trace_step
def dungeon(sio, data, btn_name, character_name, handle):
  coord = data
  charging = data[4]
  name = character_name

  dungeon_info = {
    "격전의섬": ("dungeonG.png", "2"),
    "파괴된성채": ("dungeonD.png", "1"),
    "크루마탑": ("cruma.png", "5"), # 충전석 임시
    "안타라스": ("antaras.png", "3"),
    "상아탑": ("sanga.png", "4"),
    "여명의사원": ("yomyoung.png", "5"), # 충전석 임시
    "운디네사원": ("undine.png", "5") # 충전석 임시
  }

  oman_info = {
    "오만1층": ("oman_dun.png", (319, 401, 362, 261), live, "dungeon_01")
  }

  dungeon_name = dungeon_base_name(btn_name)
  log_event("dungeon", "CONFIG", dungeon_name=dungeon_name, charging=charging)
  if dungeon_name not in dungeon_info and btn_name not in oman_info:
    return False, {"message": "잘못된 던전 이름"}

  success, _ = img_search_utils.searchImg(
    'chk.png', beforeDelay=0, afterDelay=3,
    justChk=True, chkCnt=10,
    _region=(498, 710, 223, 226)
  )

  #던전 이동 전 사냥 중지
  success, message = stop_attack()
  if not success:
    return False, {"message": message}

  if dungeon_name in dungeon_info:
    img_name, charging_key = dungeon_info[dungeon_name]
      
    # 충전석 사용
    for i in range(charging):
      keyboard(charging_key)
      time.sleep(2)

    keyboard("`") #던전
    success, _ = img_search_utils.searchImg(
      'dugeon_chk.png', beforeDelay=1, afterDelay=0,
      chkCnt=2, justChk=True, _region=(1349, 95, 264, 242)
    )
    if not success:
      return False, {"message": "던전메뉴 진입 실패"}

    # 던전 선택
    success, _ = img_search_utils.searchImg(
      img_name, beforeDelay=0, afterDelay=0.5
    )
    if not success:
      for i in range(4): #실패 시 휠 이동 후 재시도
        randMove(805, 410, 50, 50, 0)
        amount = random_position(9, 3)
        mouseWheel(-amount)
        time.sleep(0.5)

      success, _ = img_search_utils.searchImg(
        img_name, beforeDelay=0, afterDelay=0.5
      )
      if not success:
        return False, {"message": f"{btn_name} 클릭 실패"}

    # 입장하기
    success, _ = img_search_utils.searchImg(
      'dungeon_enter.png', beforeDelay=0, afterDelay=1,
      _region=(1200, 750, 400, 150)
    )
    if not success:
      return False, {"message": "입장 클릭 실패"}

    success, _ = img_search_utils.searchImg(
      'teleport_list_chk.png', beforeDelay=0, afterDelay=0.5,
      chkCnt=2, justChk=True, _region=(643, 147, 308, 225)
    )
    if not success:
      return False, {"message": "텔레포트 리스트 실패"}

    randClick(coord[0], coord[1], coord[2], coord[3], 3) #층 클릭

    # 이동 완료 체크
    success, _ = img_search_utils.searchImg(
      'chk.png', beforeDelay=1, afterDelay=2.5,
      justChk=True, chkCnt=10, _region=(498, 710, 223, 226)
    )
    if not success:
      return False, {"message": f"{btn_name} 이동 실패"}

    if btn_name == "상아탑3층":
      # 캐릭터 시야각 조정
      dragValues = {'fromStartX':940, 'toStartX':970,
                    'fromStartY':550, 'toStartY':570,
                    'fromEndX':940, 'toEndX':970,
                    'fromEndY':940, 'toEndY':970}
      serial_comm.mouseDrag(dragValues)
      time.sleep(1)

      randMove(870,545,50,50,0)
      amount = random_position(20, 20)
      mouseWheel(-amount)

      keyboard('r') #스캔 전환

      room = random.choice(["R03", "R04"])
      log_event("dungeon", "DESTINATION_SELECTED", dungeon_id="dungeon_02", goal=room)

      success = live(show_overlay=True, goal=room, dungeon_id="dungeon_02", hwnd=handle)
      if not success:
        return False, {"message": f"{room} 이동 실패"}
    else:
      keyboard('6') #순간이동

  elif btn_name in oman_info:
    img_name, region, move_func, dungeon_id = oman_info[btn_name]
    if len(data) < 6:
      return False, {"message": f"{btn_name} 이동 목적지 없음"}

    #케릭 시야각 정
    dragValues={'fromStartX':940, 'toStartX':970,'fromStartY':550,'toStartY':570,'fromEndX':940, 'toEndX':970,'fromEndY':940,'toEndY':970}
    serial_comm.mouseDrag(dragValues)
    time.sleep(1)

    randMove(870,545,50,50,0)
    amount = random_position(20, 20)
    mouseWheel(-amount)
    
    keyboard('r') #스캔 전환

    room=data[5]
    keyboard("`") #던전

    success, _ = img_search_utils.searchImg('world_dun_btn.png',beforeDelay=1, afterDelay=1, _region=(466, 171, 238, 225))
    if not success:
      return False, {"message": "월드 클릭 실패"}
    
    success, _ = img_search_utils.searchImg(img_name, beforeDelay=1, afterDelay=1, _region=region)
    if not success:
      randMove(805, 410, 50, 50, 0)
      amount = random_position(9, 3)
      mouseWheel(-amount)
      time.sleep(0.5)
      #휠 조작 후 재탐색
      success, _ = img_search_utils.searchImg(
        img_name, beforeDelay=0, afterDelay=0.5
      )
      if not success:
        return False, {"message": "오만 클릭 실패"}
      

    success, _ = img_search_utils.searchImg('dungeon_enter.png', beforeDelay=0, afterDelay=1, _region=(1200, 750, 400, 150))  #입장하기 
    if not success:
      return False, {"message": "오만 입장 클릭 실패"}

    img_search_utils.searchImg('confirm.png',beforeDelay=0, afterDelay=5, _region=(920,580,300,200))

    success, _ = img_search_utils.searchImg('oman_enter.png', beforeDelay=0, afterDelay=8, chkCnt=15, _region=(270, 170, 283, 219))  #입장하기 
    if not success:
      return False, {"message": "문지기 클릭 실패"}

    success, _ = img_search_utils.searchImg('oman_confirm.png', beforeDelay=0, afterDelay=5, _region=(942, 546, 247, 230))  #입장하기 
    if not success:
      return False, {"message": "확인 클릭 실패"}
    
    #이동 완료 체크
    success, _ = img_search_utils.searchImg('chk.png', beforeDelay=0, afterDelay=1, justChk=True, chkCnt=10, _region=(498, 710, 223, 226))
    if not success:
      return False, {"message": f"{btn_name} 이동 실패"}
    
    success = move_func(show_overlay=True, goal=room, dungeon_id=dungeon_id, hwnd=handle) #오만 이동 루틴
    if not success:
      return False, {"message": f"{room} 이동 실패"}

  #순간 이동 완료 체크
  success, _ = img_search_utils.searchImg('chk.png', beforeDelay=1, afterDelay=0, justChk=True, chkCnt=10, _region=(498, 710, 223, 226))
  if not success:
    return False, {"message": f"{btn_name} 순간이동 실패"}

  # 던전 이동 완료 후 사냥 시작
  success, message = start_attack()
  if not success:
    return False, {"message": message}
  
  img_search_utils.caputure_image(name, 387, 258, sio) #name, x, y, sio

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def set_decomposeItem(sio, data, btn_name, character_name, handle):
  coord=data
  delay=data[4]
  name=character_name
  success, _ = img_search_utils.searchImg(
    'chk.png', beforeDelay=0, afterDelay=3,
    justChk=True, chkCnt=10,
    _region=(498, 710, 223, 226)
  )
  
  keyboard("x") #환경설정
  success, _ = img_search_utils.searchImg('setting_get_btn.png', beforeDelay=1, afterDelay=1, _region=(355,370,200,200))
  if not success:
    return False, {"message": "세팅 획득 버튼클릭 실패"}

  dragValues={'fromStartX':900, 'toStartX':1015,'fromStartY':590,'toStartY':620,'fromEndX':860, 'toEndX':1000,'fromEndY':325,'toEndY':345}
  serial_comm.mouseDrag(dragValues)

  # 드래그가 제대로 되었는지 확인
  for i in range(2):
    success, _ = img_search_utils.searchImg(
      'auto_decompose_pos.png',
      beforeDelay=2, afterDelay=1, 
      justChk=True,
      _region=(575, 595, 130, 70)
    )

    if success:
      break

    if i == 1:
      return False, {"message": "드래그 실패"}

    # 실패 시 휠 재시도
    randMove(870,545,50,50,0)
    amount = random_position(40, 20)
    mouseWheel(-amount)

  if btn_name in ("일반분해ON", "일반분해OFF"):
    if btn_name == "일반분해ON":
      click_img = 'green_item_off.png'
      target_img = 'green_item_on.png'
    else: #일반분해OFF
      click_img = 'green_item_on.png'
      target_img = 'green_item_off.png'

    # 반대 상태인 경우 클릭
    img_search_utils.searchImg(
      click_img, beforeDelay=0.5, afterDelay=0,
      chkCnt=3, _region=(1025,590,100,65)
    )

    # 최종 상태 확인
    success, _ = img_search_utils.searchImg(
      target_img, beforeDelay=1, afterDelay=0,
      chkCnt=3, justChk=True, _region=(1025,590,100,65)
    )

    if not success:
      return False, {"message": f"{btn_name} 실패"}

  elif btn_name in ("고급분해ON", "고급분해OFF"):
    if btn_name == "고급분해ON":
      click_img = 'green_item_off.png'
      target_img = 'green_item_on.png'
    else: #고급분해OFF
      click_img = 'green_item_on.png'
      target_img = 'green_item_off.png'

    # 반대 상태인 경우 클릭
    img_search_utils.searchImg(
      click_img, beforeDelay=0.5, afterDelay=0,
      chkCnt=3, _region=(1200,590,100,65)
    )

    # 최종 상태 확인
    success, _ = img_search_utils.searchImg(
      target_img, beforeDelay=1, afterDelay=0,
      chkCnt=3, justChk=True, _region=(1200,590,100,65)
    )

    if not success:
      return False, {"message": f"{btn_name} 실패"}

  elif btn_name in ("희귀분해ON", "희귀분해OFF"):
    mask = data[4] if btn_name == "희귀분해ON" else 0

    regions = {
      1: (1375, 465, 100, 65),
      2: (1375, 520, 100, 65),
      4: (1375, 590, 100, 65),
    }

    for bit, region in regions.items():
      if mask & bit:
        click_img = 'green_item_off.png'
        target_img = 'green_item_on.png'
      else:
        click_img = 'green_item_on.png'
        target_img = 'green_item_off.png'

      img_search_utils.searchImg(
        click_img, beforeDelay=0.5, afterDelay=0,
        chkCnt=3, _region=region
      )

      success, _ = img_search_utils.searchImg(
        target_img, beforeDelay=1, afterDelay=0,
        chkCnt=3, justChk=True, _region=region
      )

      if not success:
        return False, {
          "message": f"{btn_name} 조건 {bit.bit_length()} 실패"
        }

  escKey()  #나가기
  time.sleep(1)
  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def decomposeItem(sio, data,btn_name, character_name, handle):
  coord=data
  delay=data[4]
  name=character_name

  success, _ = img_search_utils.searchImg(
    'chk.png', beforeDelay=0, afterDelay=3,
    justChk=True, chkCnt=10,
    _region=(498, 710, 223, 226)
  )
  
  keyboard("0") #분해
  time.sleep(1)

  randClick(1480,735,5,5,1) #분해 목록
  randClick(1395,730,10,10,1) #분해 목록 확인
  randClick(1321,735,5,5,1) #분해

  img_search_utils.searchImg('confirm.png', beforeDelay=1, afterDelay=1, chkCnt=2, _region=(920,580,300,200))
  
  img_search_utils.caputure_image(name, 1280, 340, sio) #name, x, y, sio

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def set_decomposeBook(sio, data, btn_name, character_name, handle):
  success, _ = img_search_utils.searchImg(
    'chk.png', beforeDelay=0, afterDelay=3,
    justChk=True, chkCnt=10,
    _region=(498, 710, 223, 226)
  )

  if not success:
    return False, {"message": "chk.png 확인 실패"}

  keyboard("9") #분해
  time.sleep(1)
  randClick(1480,735,5,5,0.5) #분해 목록
 
  mask = data[4]

  regions = {
    1: (1250, 355, 65, 50),
    2: (1390, 355, 65, 50),
    4: (1250, 405, 65, 50),
  }

  for bit, region in regions.items():
    if mask & bit:
      click_img = 'decomposeBook_off.png'
      target_img = 'decomposeBook_on.png'
    else:
      click_img = 'decomposeBook_on.png'
      target_img = 'decomposeBook_off.png'

    img_search_utils.searchImg(
      click_img, beforeDelay=0.5, afterDelay=0,
      chkCnt=3, _region=region
    )

    success, _ = img_search_utils.searchImg(
      target_img, beforeDelay=1, afterDelay=0,
      chkCnt=3, justChk=True, _region=region
    )

    if not success:
      return False, {
        "message": f"{btn_name} 조건 {bit.bit_length()} 실패"
      }

  randClick(1395,730,10,10,0.5) #분해 목록 확인

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def decomposeBook(sio, data,btn_name, character_name,handle):
  coord=data
  delay=data[4]
  name=character_name
  success, _ = img_search_utils.searchImg(
    'chk.png', beforeDelay=0, afterDelay=3,
    justChk=True, chkCnt=10,
    _region=(498, 710, 223, 226)
  )
  
  keyboard("9") #분해
  time.sleep(1)

  randClick(1480,735,5,5,0.5) #분해 목록
  randClick(1395,730,10,10,0.5) #분해 목록 확인
  randClick(1321,735,5,5,0.5) #분해

  img_search_utils.searchImg('confirm.png', beforeDelay=1, afterDelay=1, chkCnt=2, _region=(920,580,300,200))
  
  img_search_utils.caputure_image(name, 1280, 340, sio) #name, x, y, sio

  return True, {"action": "sleep", "message": "message:None"}

#사망체크 함수 이제 필요 없는 듯 한데.  
@trace_step
def deathChk(sio, data,btn_name, character_name, handle):
  coord=data
  delay=data[4]
  name=character_name
  img_search_utils.searchImg('confirm.png', beforeDelay=1, afterDelay=1, chkCnt=2, _region=(920,580,300,200))

  img_search_utils.caputure_image(name, 1145, 195, sio) #name, x, y, sio

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def showDiamond(sio, data, btn_name, character_name, handle):
  success, _ = img_search_utils.searchImg(
      'chk.png', beforeDelay=0, afterDelay=3,
      justChk=True, chkCnt=10,
      _region=(498, 710, 223, 226)
    )
  
  keyboard('x')
  success_1, result_1 = img_search_utils.searchImg('diamondChk_1.png', beforeDelay=1, afterDelay=0, justChk=True, _region=(840,180,100,60), accuracy=0.7)
  success_2, result_2 = img_search_utils.searchImg('diamondChk_2.png', beforeDelay=0, afterDelay=0, justChk=True, _region=(920,180,80,60), accuracy=0.7)

  if not (success_1 and success_2):
    return False, {"message": "다이아 이미지서치 실패"}

  x = result_1.left + result_1.width
  capture_width = result_2.left - x
  y, height = 190, 35
  config = "--psm 7 -c tessedit_char_whitelist=0123456789,"
  binary_val = 150

  success, text = img_search_utils.capture_text_from_region(x, y, capture_width, height, config, binary_val)
  if not success:
    return False, {"message": text}

  numbers = ''.join(re.findall(r'\d+', re.sub(r"[.,]", "", text)))
  if not numbers:
    return False, {"message": "다이아 숫자 추출 실패"}

  escKey()
  sio.emit("get_diamond", [numbers, character_name])
  return True, {"action": "sleep", "message": "다이아 확인 완료"}

@trace_step
def useItem(sio, data,btn_name, character_name, handle):
  coord=data
  delay=data[4]
  name=character_name
  success, _ = img_search_utils.searchImg(
      'chk.png', beforeDelay=0, afterDelay=3,
      justChk=True, chkCnt=10,
      _region=(498, 710, 223, 226)
    )
  
  x, y, width, height = 1255,315, 310, 330 #매칭 위치
  match_list=["gift_1.png","gift_2.png"]
  
  keyboard('i') #인벤토리
  time.sleep(1)
  randClick(1520,735,5,5,1) 
  randClick(1450,520,10,5,1)  #일괄사용 클릭

  
  coordinates = []
  matched_images = []

  success, match_data = img_search_utils.img_matchTemplate(
    match_list, x, y, width, height, find_all=True
  )

  if success:
    for img_data in match_data["found"]:
      matched_images.append(img_data[0])
      coordinates.append(img_data[2])

  success, _ = img_search_utils.searchImg(
    'select_all.png', beforeDelay=0, afterDelay=1,
    _region=(1188, 574, 267, 222)
  )

  if not success:
    return False, {"message": "모두 선택 실패"}

  for item_x, item_y in coordinates:
    randClick(item_x, item_y, 5, 5, 1)

  # 기존에 검출된 이미지만 다시 검사
  if matched_images:
    time.sleep(3)
    success, match_data = img_search_utils.img_matchTemplate(
      matched_images, x, y, width, height, find_all=True
    )

    if not success or match_data["not_found"]:
      return False, {"message": "아이템 선택 해제 확인 실패"}

  randClick(1405, 740, 5, 5, 10)  # 일괄 사용

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def agasion(sio, data,btn_name, character_name, handle):
  coord=data
  delay=data[4]
  name=character_name
  success, _ = img_search_utils.searchImg(
      'chk.png', beforeDelay=0, afterDelay=3,
      justChk=True, chkCnt=10,
      _region=(498, 710, 223, 226)
    )
  
  keyboard("i")
  time.sleep(1)
  randClick(925,460,5,5,1) #왼쪽 메뉴 클릭

  while True:
    randClick(1000,555,5,5,0.5) #첫 번째 카드 클릭
    randClick(1000,555,5,5,0)
    success, _ = img_search_utils.searchImg('agasionFirstChk.png', beforeDelay=1, afterDelay=0, justChk=True, _region=(800,750,300,200))
    if not success:
      success, _ = img_search_utils.searchImg('direct_result.png', beforeDelay=1, afterDelay=0, justChk=True, _region=(800,750,300,200))
      if not success:
        break
    for j in range(30):
      keyboard("y")
      time.sleep(1)
      keyboard("y")
      success, _ = img_search_utils.searchImg('agasionExit.png', beforeDelay=1, afterDelay=1, chkCnt=3,_region=(830,775,300,140))
      if success:
        break

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def itemDelete(sio, data,btn_name, character_name, handle):
  coord=data
  delay=data[4]
  name=character_name
  success, _ = img_search_utils.searchImg(
      'chk.png', beforeDelay=0, afterDelay=3,
      justChk=True, chkCnt=10,
      _region=(498, 710, 223, 226)
    )
  
  keyboard('v')
  img_search_utils.searchImg('stop_schedule.png',beforeDelay=2, afterDelay=1, chkCnt=2, _region=(1329, 724, 236, 222))
  
  escKey()  #나가기
  time.sleep(1)

  keyboard("i")
  
  success, _ = img_search_utils.searchImg('weapon_menu.png', beforeDelay=1, afterDelay=1, _region=(818, 295, 231, 232))
  if not success:
    return False, {"message": "장비 메뉴 실패"}
  
  x,y=1000, 400 #초기 x,y좌표
  for i in range(8):
    randClick(x,y,5,5,0.5) #아이템클릭
    randClick(1305,740,5,5,0.5) #아이템 삭제 아이콘
    success, _ = img_search_utils.searchImg('item_delete_confirm.png', beforeDelay=0, afterDelay=0.5, _region=(875,585,400,200))
    if not success:
      success, _ = img_search_utils.searchImg('confirm.png', beforeDelay=0, afterDelay=0.5, _region=(941, 546, 250, 231))
      if not success:
        return False, {"message": "아이템 삭제1 실패"}
      x+=75
      continue
      
    success, _ = img_search_utils.searchImg('confirm.png', beforeDelay=0, afterDelay=0.5, _region=(941, 546, 250, 231))
    if not success:
      return False, {"message": "아이템 삭제2 실패"}
    x+=75

  # success, _ = img_search_utils.searchImg('chk.png', beforeDelay=1, afterDelay=0, justChk=True, chkCnt=10,_region=(910,180,230,70))
  # if not success:
  #   return False, {"message": "아이템 삭제 실패"}
  
  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def paper(sio, data,btn_name, character_name, handle):
  coord=data
  delay=data[4]
  name=character_name
  success, _ = img_search_utils.searchImg(
      'chk.png', beforeDelay=0, afterDelay=3,
      justChk=True, chkCnt=10,
      _region=(498, 710, 223, 226)
    )
  
  keyboard("i")
  time.sleep(1)
  randClick(925,405,5,5,1) #왼쪽 메뉴 클릭
  randClick(1000,475,10,10,0.5)
  randClick(1373,737,5,5,0.5)
  success, _ = img_search_utils.searchImg('paper_make.png', beforeDelay=1, afterDelay=1, _region=(1255,488,200,100))
  if not success:
    return False, {"message": "제작 클릭 실패"}

  success, _ = img_search_utils.searchImg('sintak.png', beforeDelay=0, afterDelay=2, _region=(740,365,750,340))
  if not success:
    return False, {"message": "신탁서 클릭 실패"}
  
  for i in range(6):
    success, _ = img_search_utils.searchImg('sintak.png', beforeDelay=0, afterDelay=0, justChk=True, _region=(400,275,250,160))
    if not success:
      return False, {"message": "신탁서 체크 실패"}
    randClick(630,345,10,10,0.5)
    randClick(1050,825,5,5,0.5) #max클릭
    randClick(1450,825,10,10,1) #제작클릭

    success, _ = img_search_utils.searchImg('createCancel.png', beforeDelay=1, afterDelay=0, justChk=True, _region=(1340,765,300,200))
    if not success:
      break
    time.sleep(3)
    randClick(945,820,10,10,3)  #건너뛰기
    randClick(945,820,10,10,0.5) #확인

  escKey()  #나가기
  
  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def event_store(sio, data,btn_name, character_name, handle):
  coord=data
  delay=data[4]
  name=character_name
  success, _ = img_search_utils.searchImg(
      'chk.png', beforeDelay=0, afterDelay=3,
      justChk=True, chkCnt=10,
      _region=(498, 710, 223, 226)
    )
  
  keyboard('7')
  
  success, _ = img_search_utils.searchImg('event_store1.png', beforeDelay=1, afterDelay=4, chkCnt=10)  
  if not success:
    return False, {"message": "이벤트상점 클릭 실패"}
    
  success, _ = img_search_utils.searchImg('auto_get.png', beforeDelay=1, afterDelay=1, chkCnt=30, _region=(1210,740,300,200))  
  if not success:
    return False, {"message": "일일상품담기 실패"}
  
  
  # for i in range(2):
  #   randClick(475,380,10,10,0.5)

  randClick(1450,825,5,5,0.5) #구매 결정
  randClick(1050,650,5,5,0.5) #확인
  escKey()
  time.sleep(0.5)

  # result=client_utils.searchImg('event_store2.png', beforeDelay=1, afterDelay=3, chkCnt=10)  
  # if(result==0):
  #   return 0, "이벤트상점 클릭 실패"
    
  # result=client_utils.searchImg('dailyProduct.png', beforeDelay=1, afterDelay=1, chkCnt=30)  
  # if(result==0):
  #   return 0, "일일상품담기 실패"
  
  # # for i in range(8):
  # #   randClick(490,465,10,10,0)

  # randClick(1475,830,5,5,0) #구매 결정
  # randClick(1050,650,5,5,0) 
  # escKey()

  result=normalHunting(sio, data,btn_name, character_name, handle)
  return result

#거리 40M
@trace_step
def fourty(sio, data,btn_name, character_name, handle):
  coord=data
  delay=data[4]
  name=character_name
  success, _ = img_search_utils.searchImg(
      'chk.png', beforeDelay=0, afterDelay=3,
      justChk=True, chkCnt=10,
      _region=(498, 710, 223, 226)
    )
  
  keyboard("x") #환경설정

  success, _ = img_search_utils.searchImg('fourty_meter.png', beforeDelay=1, afterDelay=1, _region=(1065,710,550,200)) 
  if not success:
    return False, {"message": "40M 클릭 실패"}

  img_search_utils.caputure_image(name, 1300, 720, sio) #name, x, y, sio

  escKey()  #나가기

  return True, {"action": "sleep", "message": "message:None"}

#거리 제한없음
@trace_step
def unlimit(sio, data,btn_name, character_name, handle):
  coord=data
  delay=data[4]
  name=character_name
  success, _ = img_search_utils.searchImg(
      'chk.png', beforeDelay=0, afterDelay=3,
      justChk=True, chkCnt=10,
      _region=(498, 710, 223, 226)
    )
  
  keyboard("x") #환경설정
  

  success, _ = img_search_utils.searchImg('unlimit_meter.png', beforeDelay=1, afterDelay=1, _region=(1065,710,550,200)) 
  if not success:
    return False, {"message": "제한없음 클릭 실패"}

  img_search_utils.caputure_image(name, 1450,720, sio) #name, x, y, sio

  escKey()  #나가기

  return True, {"action": "sleep", "message": "message:None"}

#데일리 출석 루틴
@trace_step
def daily(sio, data, btn_name, character_name, handle):
  list_cnt=data[4]  #궁극적으로는 출석체크 목록갯수를 저절로 파악하게 만들어야된다.
  success, _ = img_search_utils.searchImg(
      'chk.png', beforeDelay=0, afterDelay=3,
      justChk=True, chkCnt=10,
      _region=(498, 710, 223, 226)
    )
  
  keyboard(";") #출석

  #빨간색 점 없애는 루틴
  chk_y=320
  for i in range(list_cnt):
    randClick(1485,chk_y,10,10,0.5)
    chk_y+=80
  
  y = 255
  for i in range(list_cnt):
    region = (1530, y, 100, 70)
    
    success, result = img_search_utils.searchImg('dailyRedDotChk.png', beforeDelay=0, afterDelay=0, justChk=True, chkCnt=2, _region=region) 
    if success:
      randClick(result.left-100, result.top+30,10,10,1)
      success, _ = img_search_utils.searchImg('accept.png', beforeDelay=1, afterDelay=1, _region=(1105,420,400,200)) 
      if success:
        success, _ = img_search_utils.searchImg('confirm.png', beforeDelay=1, afterDelay=0, _region=(920,580,300,200)) 
    y += 80 #y축 80씩 증가
 
  #데일리 나가기
  escKey()

  return True, {"action": "sleep", "message": "데일리 출석 완료"}

#혈맹 출석 루틴
@trace_step
def guild(sio, data, btn_name, character_name, handle):
  success, _ = img_search_utils.searchImg(
      'chk.png', beforeDelay=0, afterDelay=3,
      justChk=True, chkCnt=10,
      _region=(498, 710, 223, 226)
    )
  
  keyboard('.')
  success, _ = img_search_utils.searchImg('guild_chk.png', beforeDelay=0, afterDelay=0.5, justChk=True, _region=(1352, 100, 257, 235)) 
  if not success:
    return False, {"message": "혈맹 진입 실패"}
 
  # success, _ = img_search_utils.searchImg('guildAttendance.png', beforeDelay=1, afterDelay=1, accuracy=0.9,_region=(500,610,300,150)) 
  # if not success:
  #   return False, {"message": "혈맹 체크 실패"}
  success, _ = img_search_utils.check_brightness((622, 684, 90, 22), threshold=35)
  if not success: 
    return False, {"message": "출석 실패"}
    
  randClick(915, 820, 20, 20, 0)  #기부
  
  success, _ = img_search_utils.searchImg('donation.png', beforeDelay=1, afterDelay=1,_region=(440,660,400,200)) 
  if not success:
    return False, {"message": "일괄기부 실패"}
  
  img_search_utils.searchImg('confirm.png',beforeDelay=1, afterDelay=1, _region=(920,580,300,200))
  
  escKey()  #기부 나가기
  escKey()  #혈맹 나가기

  return True, {"action": "sleep", "message": "혈맹 출석 및 기부 완료"}

@trace_step
def store(sio, data, btn_name, character_name, handle):
  success, _ = img_search_utils.searchImg(
      'chk.png', beforeDelay=0, afterDelay=3,
      justChk=True, chkCnt=10,
      _region=(498, 710, 223, 226)
    )
  
  #상점 클릭
  keyboard('u')
  
  # 광고 확인 및 제거
  ad_success, _ = img_search_utils.searchImg(
    'adChk.png', beforeDelay=5, afterDelay=1,
    _region=(243, 679, 293, 221)
  )

  # 교환소 확인 및 클릭
  success, _ = img_search_utils.searchImg(
    'exchange.png', beforeDelay=0, afterDelay=1,
    _region=(340, 210, 1260, 160)
  )

  # 두 이미지 모두 미검출 시 광고 제거 재시도
  if not ad_success and not success:
    log_event("store", "AD_FALLBACK", "CLICK_REQUESTED")
    randClick(360, 780, 50, 15, 1)  #광고 클릭

    success, _ = img_search_utils.searchImg(
      'exchange.png', beforeDelay=0, afterDelay=1,
      _region=(340, 210, 1260, 160)
    )

  if not success:
    return False, {"message": "교환소 클릭 실패"}
  
  # #품절 체크
  # result=img_search_utils.searchImg('soldoutChk.png', beforeDelay=0, afterDelay=0, chkCnt=3, _region=(600,660,750,200))
  # if(result==1):
  #   return 0, "솔드아웃"

  # #--2주년 기념 상품 임시 루틴
  # #일괄 구매
  # result=img_search_utils.searchImg('allBuy.png', beforeDelay=0, afterDelay=1, _region=(1300,790,350,200))
  # if(result==0):
  #   return 0, "일괄구매 실패"

  # randClick(1045,780,10,10,3) #구매 클릭
  # #--여기까지

  pic_lists=["pandora.png","leah_castle.png"]
  for pic in pic_lists:
    success, _ = img_search_utils.searchImg(pic, beforeDelay=1, afterDelay=1, accuracy=0.9, _region=(1360,315,200,250)) 
    #일괄 구매
    success, _ = img_search_utils.searchImg('allBuy.png', beforeDelay=0, afterDelay=1, _region=(1300,790,350,200))
    if not success:
      return False, {"message": "일괄구매 실패"}
  
    randClick(1045,780,10,10,5) #구매 클릭  #여기 시간을 3초, 5초 이런식으로 조절하고 싶은대 루틴마다 다르게

  #상점 나가기
  escKey()
  time.sleep(0.5)

  return True, {"action": "sleep", "message": "상점 구매 완료"}

@trace_step
def seasonpass(sio, data,btn_name, character_name, handle):
  coord=data
  cnt=data[4]
  name=character_name

  #빨간 픽셀
  ranges = [
    ((0, 120, 80), (10, 255, 255)),
    ((170, 120, 80), (179, 255, 255))
  ]
  
  keyboard("z") #시즌패스 
  success, _ = img_search_utils.searchImg(
          'seasonpass_chk.png',
          beforeDelay=1,
          afterDelay=0.5,
          justChk=True,
          _region=(1286, 97, 325, 240)
        )
  if not success:
    raise RuntimeError("시즌패스 진입 실패")

  for x in range(580, 1541, 240): #목록 탐색
    success, _ = img_search_utils.check_hsv_pixels(x-12, 253, 25, 25, ranges)

    if not success:
      continue

    randClick(x-100, 280, 30, 10, 0.5)  #목록 클릭
    for _ in range(15): #매일 패스
      success, _ = img_search_utils.searchImg(
        'getSeason.png',
        beforeDelay=0,
        afterDelay=1,
        chkCnt=3,
        _region=(1080, 330, 240, 475)
      )

      if not success:
        break
    else:
      raise RuntimeError("시즌패스 획득 반복 횟수 초과")
    
    success, _ = img_search_utils.check_hsv_pixels(353, 405, 25, 25, ranges) #주간 패스
    if success:
      randClick(380, 430, 10, 10, 0.5) #주간 패스 클릭
      for _ in range(10): #주간 패스
        success, _ = img_search_utils.searchImg(
          'getSeason.png',
          beforeDelay=0,
          afterDelay=1,
          chkCnt=3,
          _region=(1080, 330, 240, 475)
        )
        if not success:
          break
      else:
        raise RuntimeError("시즌패스 획득 반복 횟수 초과")

    randClick(1325, 825, 10, 10, 2) #보상 받기
    img_search_utils.searchImg(
      'confirm.png',
      beforeDelay=0,
      afterDelay=1.5,
      chkCnt=3,
      _region=(920, 580, 300, 200)
    )

  img_search_utils.caputure_image(name, 1175,365, sio) #name, x, y, sio
  
  escKey()  #나가기
  time.sleep(0.5)

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def make_item(sio, data, btn_name, character_name, handle):
  coord=data
  cnt=data[4]
  name=character_name

  keyboard("-") #제작
  time.sleep(2)

  success, _ = img_search_utils.searchImg('armor.png', beforeDelay=0, afterDelay=1,_region=(475,215,500,150))
  if not success:
    return False, {"message": "방어구 클릭 실패"}
  
  success, _ = img_search_utils.searchImg('half_plate.png', beforeDelay=0, afterDelay=1,_region=(480,270,400,300))
  if not success:
    return False, {"message": "플레이트 클릭 실패"}

  for i in range(cnt):
    randClick(1260,825,5,5,0.5)
  
  success, _ = img_search_utils.searchImg('make.png', beforeDelay=0, afterDelay=6,_region=(1315,745,250,200))
  if not success:
    return False, {"message": "제작 클릭 실패"}
  
  success, _ = img_search_utils.searchImg('white_confirm.png', beforeDelay=0, afterDelay=1, chkCnt=10, _region=(830,735,250,200))
  if not success:
    return False, {"message": "확인 클릭 실패"}
  
  escKey()  #나가기

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def party_dun_entry(sio, data,btn_name, character_name, handle):
  coord=data
  cnt=data[4]
  name=character_name

  keyboard('t') #파티설정
  success, _ = img_search_utils.searchImg('party_dun_entry.png',beforeDelay=1, afterDelay=1, _region=(960, 755, 200, 100))
  if not success:
    randClick(950,795,5,5,0.5)

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def unparty(sio, data,btn_name, character_name, handle):
  coord=data
  cnt=data[4]
  name=character_name

  success, _ = img_search_utils.searchImg('trophy.png',beforeDelay=0, afterDelay=0, justChk=True, _region=(733, 504, 251, 257))
  if success:
    randClick(865,480,30,30,1)  #전리품 확인 클릭

  randClick(568,345,3,3,1)  #미니맵으로 전환 클릭

  randClick(525,410,10,10,1)  #파티해제 클릭 (이게 제대로 안되면 해제 되었는지 확인을 해 주어야 할듯.)
  # success, _ = img_search_utils.searchImg('unparty.png',beforeDelay=0.5, afterDelay=0.5, _region=(485, 365, 150, 150))
  # if not success:
  #   return False, {"message": "파티해제 실패"}
  success, _ = img_search_utils.searchImg('confirm.png',beforeDelay=0, afterDelay=0.5, _region=(880, 570, 320, 200))
  if not success:
    return False, {"message": "확인 실패"}

  result=normalHunting(sio, data, btn_name, character_name, handle)
  return result

@trace_step
def party_dungeon(sio, data, btn_name, character_name, handle):
  coord = data
  charging = data[4]

  weekday_dungeon = {
    0: "카이트해적",    # 월요일
    1: "네뷸라이트",    # 화요일
    2: "회색제단",     # 수요일
    3: "최후정원",     # 목요일
    4: "케트라",        # 금요일
    5: "봉인사원",      # 토요일
    6: "봉인사원"       # 일요일
  }

  btn_name = weekday_dungeon[datetime.now().weekday()]

  dungeon_info = {
    "봉인사원": "sealing_temple.png",
    "카이트해적": "kite_pirates.png",
    "네뷸라이트": "nebul.png",
    "회색제단": "gray_ash.png",
    "최후정원": "last_garden.png",
    "케트라": "ketra.png"
  }

  if btn_name not in dungeon_info:
    return False, {"message": "잘못된 던전 이름"}

  keyboard("`")  # 던전
  success, _ = img_search_utils.searchImg(
    'party.png',
    beforeDelay=1, afterDelay=1,
    _region=(630, 230, 400, 100)
  )
  if not success:
    return False, {"message": "파티클릭 실패"}

  # 충전석 사용
  for i in range(charging):
    keyboard("2")
    time.sleep(2)

  # 드래그가 필요한 던전
  if btn_name in ("회색제단", "케트라"):
    dragValues = {
      'fromStartX': 680, 'toStartX': 980,
      'fromStartY': 650, 'toStartY': 750,
      'fromEndX': 680, 'toEndX': 980,
      'fromEndY': 120, 'toEndY': 160
    }
    serial_comm.mouseDrag(dragValues)
    time.sleep(2)

  # 던전 선택
  success, _ = img_search_utils.searchImg(
    dungeon_info[btn_name],
    beforeDelay=1, afterDelay=1
  )
  if not success:
    return False, {"message": f"{btn_name} 클릭 실패"}

  # 입장 신청
  success, _ = img_search_utils.searchImg(
    'request_enter.png',
    beforeDelay=0, afterDelay=1,
    _region=(1200, 750, 400, 150)
  )
  if not success:
    return False, {"message": f"{btn_name} 입장 클릭 실패"}

  # 층 선택
  randClick(coord[0], coord[1], coord[2], coord[3], 1)

  success, _ = img_search_utils.searchImg(
    'confirm_enter.png',
    beforeDelay=0, afterDelay=1,
    _region=(880, 570, 320, 200)
  )
  if not success:
    return False, {"message": f"{btn_name} 입장신청 확인 실패"}

  return go_home(sio, data, btn_name, character_name, handle)

@trace_step
def go_home(sio, data, btn_name, character_name, handle):
  coord=data
  charging=data[4]
  name=character_name
  
  img_search_utils.caputure_image(name, 355, 410, sio) #name, x, y, sio

  keyboard('7') #귀환
  success, _ = img_search_utils.searchImg('chk.png', beforeDelay=7, afterDelay=2, justChk=True, chkCnt=10, _region=(498, 710, 223, 226))
  if not success:
    return False, {"message": f"{btn_name} 이동 실패"}
  
  success, message = start_attack()
  if not success:
    return False, {"message": message}

  return True, {"action": "sleep", "message": "message:None"}


@trace_step
def class_add(sio, data, btn_name, character_name, handle):
  coord=data
  cnt=data[4]
  name=character_name

  keyboard("l") #클래스 합성
  time.sleep(2)

  success, _ = img_search_utils.searchImg('class_add.png', beforeDelay=0, afterDelay=3,_region=(360,240,700,100))
  if not success:
    return False, {"message": "합성 클릭 실패"}

  for i in range(cnt):
    keyboard("y")
    time.sleep(1)
  
  escKey()
  time.sleep(1)
  escKey()  #나가기

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def aga_add(sio, data, btn_name, character_name, handle):
  coord=data
  cnt=data[4]
  name=character_name

  keyboard("q") #아가시온 합성
  time.sleep(2)

  success, _ = img_search_utils.searchImg('class_add.png', beforeDelay=0, afterDelay=3,_region=(360,240,700,100))
  if not success:
    return False, {"message": "합성 클릭 실패"}

  for i in range(cnt):
    keyboard("y")
    time.sleep(1)
  
  escKey()
  time.sleep(1)
  escKey()  #나가기

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def item_exchange(sio, data, btn_name, character_name, handle):
  coord=data
  cnt=data[4]
  name=character_name

  keyboard("n") #거래소

  success, _ = img_search_utils.searchImg('add_sell.png', beforeDelay=2, afterDelay=1,_region=(530,255,600,100))
  if not success:
    return False, {"message": "판매등록 실패"}

  randClick(1363,338,10,10,1) #장비메뉴

  slot_x=1286
  for i in range(3):
    randClick(slot_x,408,10,10,0) #장비클릭
    success_1, _ = img_search_utils.searchImg('low_sell_text.png', beforeDelay=0, afterDelay=0, justChk=True, _region=(965,460,300,100), accuracy=0.7)

    if success_1:
      x, capture_width=1234, 50
      y, height = 486, 35 
      config="--psm 7 -c tessedit_char_whitelist=0123456789,"
      binary_val=150
    
      success, text = img_search_utils.capture_text_from_region(x, y, capture_width, height, config, binary_val)
      if not success:
        return False, {"message": text}
      numbers = ''.join(re.findall(r'\d+', re.sub(r"[.,]", "", text)))
      if not numbers:
        return False, {"message": "판매가 숫자 추출 실패"}
      if numbers=="10":
        randClick(1052,815,10,10,1) #확인 클릭
        randClick(1040,690,10,10,1) #등록 클릭
      else:
        escKey()
        slot_x=slot_x+77
    else:
      break
  escKey()  #나가기

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def re_exchange(sio, data, btn_name, character_name, handle):
  coord=data
  cnt=data[4]
  name=character_name

  keyboard("n") #거래소

  success, _ = img_search_utils.searchImg('add_sell.png', beforeDelay=2, afterDelay=2,_region=(530,255,600,100))
  if not success:
    return False, {"message": "판매등록 실패"}

  randClick(1125,833,10,10,0.5) #모두선택
  randClick(1447,833,10,10,0) #선택 재등록
  success, _ = img_search_utils.searchImg('confirm.png',beforeDelay=0, afterDelay=1, _region=(920,580,300,200))
  if success:
    time.sleep(50)
    
  escKey()  #나가기

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def get_exchange(sio, data, btn_name, character_name, handle):
  coord=data
  cnt=data[4]
  name=character_name

  keyboard("n") #거래소
  time.sleep(2)

  randClick(777,275,10,10,1) #정산

  randClick(1450,835,10,10,0.5) #정산 확인
    
  escKey()  #나가기

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def magic_ink(sio, data, btn_name, character_name, handle):
  coord=data
  cnt=data[4]
  name=character_name

  #상점 클릭
  keyboard('u')
  
  success, _ = img_search_utils.searchImg('adChk.png', beforeDelay=4, afterDelay=1, _region=(235,665,350,235))  #광고 체크 
  #광고 없으면 그냥 진행 (예외처리 필요 없음)

  #교환소 클릭
  success, _ = img_search_utils.searchImg('exchange.png', beforeDelay=0, afterDelay=1, _region=(340,210,1260,160))
  if not success:
    escKey()
    return False, {"message": "교환소 클릭 실패"}
  
  randClick(1405,545,10,10,0) #사제의뢰 클릭

  success, _ = img_search_utils.searchImg('ink.png', beforeDelay=0, afterDelay=1, _region=(355,335,1000,200))
  if not success:
    escKey()
    return False, {"message": "잉크 클릭 실패"}

  randClick(1045,705,10,10,1) #구매
    
  escKey()  #나가기
  time.sleep(1)

  return True, {"action": "sleep", "message": "message:None"}


@trace_step
def move_window(sio, data, btn_name, character_name, handle):
  coord=data
  cnt=data[4]
  name=character_name
  win32gui.SetWindowPos(
    handle,
    None,
    320, 180,      # x, y
    0, 0,      # width, height (무시)
    win32con.SWP_NOSIZE | win32con.SWP_NOZORDER
)

  return True, {"action": "sleep", "message": "message:None"}


@trace_step
def gameExe_adRemove(sio, data, btn_name, character_name, handle):
  coord=data
  cnt=data[4]
  name=character_name
  success, _ = img_search_utils.searchImg('adChk.png', beforeDelay=0.5, afterDelay=0.5, _region=(235,665,350,235))  #광고 체크 

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def open_box(sio, data, btn_name, character_name, handle):
  keyboard("i")
  time.sleep(1)
  randClick(930, 405, 5, 5, 1)

  x, y = 1290, 475

  for i in range(4):
    randClick(x, y, 5, 5, 0.5)
    randClick(x, y, 5, 5, 0.5)

    # 희귀 조각 상자 확인
    success, _ = img_search_utils.searchImg(
      'make_blue.png', beforeDelay=0, afterDelay=0.5,
      _region=(780, 425, 400, 140)
    )

    # 희귀 조각 상자가 아니면 충전석 상자 확인
    if not success:
      success, center = img_search_utils.find_hsv_center(
        780, 425, 400, 140,
        lower=(0, 0, 200),
        upper=(179, 30, 255),
        min_area=300
      )

      if not success:
        x += 75
        continue

      box_x, box_y = center
      randClick(box_x, box_y, 10, 10, 0.5)

    # 두 종류의 상자 공통 처리
    img_search_utils.searchImg(
      'max_click.png', beforeDelay=0, afterDelay=0.5,
      _region=(895, 525, 300, 200)
    )

    img_search_utils.searchImg(
      'box_confirm.png', beforeDelay=0, afterDelay=0.5,
      _region=(910, 645, 320, 200)
    )

    x += 75

  return True, {"action": "sleep", "message": "상자 열기 완료"}

@trace_step
def petGaho(sio, data, btn_name, character_name, handle):
  coord=data
  cnt=data[4]
  name=character_name
  
  keyboard('-')
  success, _ = img_search_utils.searchImg('gita.png', beforeDelay=0, afterDelay=1, _region=(480,230,1000,150))
  if not success:
    return False, {"message": "기타 클릭 실패"}
  
  success, _ = img_search_utils.searchImg('somopum.png', beforeDelay=0, afterDelay=1, _region=(320,267,150,600))
  if not success:
    return False, {"message": "소모품 클릭 실패"}
  
  success, _ = img_search_utils.searchImg('pet.png', beforeDelay=0, afterDelay=1, _region=(440,290,150,600))
  if not success:
    return False, {"message": " 펫 클릭 실패"}
  
  randClick(615,425,10,10,0.5) #펫의 가호 기초단련
  for i in range(9):
    randClick(1260,825,5,5,0.5)

  success, _ = img_search_utils.searchImg('make.png', beforeDelay=0, afterDelay=6,_region=(1315,745,250,200))
  if not success:
    return False, {"message": "제작 클릭 실패"}
  randClick(940,825,10,10,2)  #건너뛰기

  success, _ = img_search_utils.searchImg('white_confirm.png', beforeDelay=0, afterDelay=1, chkCnt=10, _region=(830,735,250,200))
  if not success:
    return False, {"message": "확인 클릭 실패"}
  
  randClick(615,505,10,10,0.5) #펫의 가호 공격
  for i in range(19):
    randClick(1260,825,5,5,0.5)

  success, _ = img_search_utils.searchImg('make.png', beforeDelay=0, afterDelay=6,_region=(1315,745,250,200))
  if not success:
    return False, {"message": "제작 클릭 실패"}
  randClick(940,825,10,10,2)  #건너뛰기
  
  success, _ = img_search_utils.searchImg('white_confirm.png', beforeDelay=0, afterDelay=1, chkCnt=10, _region=(830,735,250,200))
  if not success:
    return False, {"message": "확인 클릭 실패"}
  
  escKey()

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def heal(sio, data, btn_name, character_name, handle):
  coord=data
  cnt=data[4]
  name=character_name
  
  if btn_name == "힐ON":
    x = 960
  elif btn_name == "힐OFF":
    x = 1090
  else:
    return False, {"message": "잘못된 힐 명령"}

  keyboard('k') #스킬 창
  success, _ = img_search_utils.searchImg(
        'confirm_skill.png', beforeDelay=1, afterDelay=0, justChk=True,
        _region=(1171, 171, 235, 225)
      )
  if not success:
    #실패로 처리 할지 다시 'k'를 누르게 할지 생각해보자. 일단 실패로.
    return False, {"message": "스킬 창 실패"}

  for i in range(3):
    success, _ = img_search_utils.searchImg(
      'heal.png', beforeDelay=1, afterDelay=1, chkCnt=2,
      _region=(1239, 548, 236, 238)
    )

    if success:
      break

    if i ==1: #드래그 실패 시 휠 시도
      randMove(1420,500,50,50,0)
      amount=random_position(8,2)
      
      for _ in range(3):
        mouseWheel(amount)
        time.sleep(0.4)
      continue
    if i ==2:
      escKey()
      return False, {"message": "힐 실패"}

    #실패 시 드래그 및 휠 조작
    dragValues={'fromStartX':1400, 'toStartX':1500,'fromStartY':360,'toStartY':400,'fromEndX':1400, 'toEndX':1500,'fromEndY':900,'toEndY':950}
    serial_comm.mouseDrag(dragValues)
    time.sleep(2)
    

  randClick(1505,735,5,5,1)
  randClick(x,345,5,5,1)
  escKey()
  time.sleep(1)

  return True, {"action": "sleep", "message": "message:None"}

@trace_step
def reset(sio, data, btn_name, character_name, handle):
  success, _ = img_search_utils.searchImg(
    'chk.png', beforeDelay=0, afterDelay=3,
    justChk=True, chkCnt=10,
    _region=(498, 710, 223, 226)
  )
  
  for _ in range(3):
    escKey()
    success, _ = img_search_utils.searchImg(
      'reset_chk.png', beforeDelay=0, afterDelay=0.5,
      chkCnt=3, _region=(730, 546, 250, 231)
    )

    if success:
      return True, {"action": "sleep", "message": "초기화 완료"}

  return False, {"message": "초기화 실패"}

@trace_step
def guild_house(sio, data, btn_name, character_name, handle):
  keyboard('5')
  time.sleep(5)
  success, _ = img_search_utils.searchImg('chk.png', beforeDelay=1, afterDelay=0.5, justChk=True, chkCnt=10, _region=(498, 710, 223, 226))
  if not success:
    return False, {"message": f"{btn_name} 이동 실패"}
  
  success, result = scan(sio, data, "스캔ON", character_name, handle)
  if not success:
    return False, result
  success, message = start_attack()
  if not success:
    return False, {"message": message}
  return True, {"action": "sleep", "message": "아지트 완료"}

@trace_step
def raid(sio, data, btn_name, character_name, handle):
  success, _ = img_search_utils.searchImg(
    'guild_manager.png',
    beforeDelay=0, afterDelay=3,
    _region=(366, 168, 244, 222)
  )
  if not success:
    return False, {"message": "관리인 클릭 실패"}
  
  success, _ = img_search_utils.searchImg('guild_manager_chk.png', beforeDelay=0, afterDelay=0.5, justChk=True, chkCnt=10, _region=(1158, 98, 358, 234))
  if not success:
    return False, {"message": f"혈맹관리인 실패"}
  
  raid_info = {
    "여왕개미": ("queen_ant.png", (393, 177, 287, 233), "w", 5000),
    "크루마": ("mutant_cruma.png", (390, 278, 290, 233), "a", 4000),
    "수스켑터": ("core_sus.png", (444, 383, 286, 229), "w", 4000),
    "드래곤": ("dragon.png", (391, 484, 267, 232), "s", 2000)
  }

  if btn_name not in raid_info:
    return False, {"message": "잘못된 레이드 이름"}

  img_name, region, move_key, move_ms = raid_info[btn_name]

  success, _ = img_search_utils.searchImg(
    img_name,
    beforeDelay=0, afterDelay=0.5,
    _region=region
  )
  if not success:
    return False, {"message": f"{btn_name} 실패"}

  success, _ = img_search_utils.searchImg(
      "guild_enter.png",
      beforeDelay=0, afterDelay=4,
      _region=(1244, 717, 285, 233)
    )
  if not success:
    return False, {"message": "레이드 입장 실패"}
  #이동 완료 체크
  success, _ = img_search_utils.searchImg('raid_chk.png', beforeDelay=0, afterDelay=0.5, justChk=True, chkCnt=10, _region=(1239, 102, 221, 224))
  if not success:
    return False, {"message": f"{btn_name} 이동 실패"}
  
  keyboard("r")
  time.sleep(1)
  keyboard(move_key, move_ms)
  success, message = start_attack()
  if not success:
    return False, {"message": message}

  return True, {"action": "sleep", "message": "레이드 완료"}

@trace_step
def scan(sio, data, btn_name, character_name, handle):
  keyboard('h')

  for i in range(2):
    success, _ = img_search_utils.searchImg(
      'scan_pos.png',
      beforeDelay=1, afterDelay=0,
      justChk=True, chkCnt=3,
      _region=(378, 292, 267, 226)
    )

    if success:
      break

    if i == 0:
      dragValues = {
        'fromStartX': 760, 'toStartX': 800,
        'fromStartY': 390, 'toStartY': 420,
        'fromEndX': 760, 'toEndX': 800,
        'fromEndY': 900, 'toEndY': 950
      }
      serial_comm.mouseDrag(dragValues)

  if not success:
    return False, {"message": "스캔 설정 실패"}
 
  if btn_name == "스캔ON":
    img_name = "scan_on.png"
    scan_region = (1085, 291, 230, 225)
    brightness_region = (1185, 393, 30, 21)
  else:
    img_name = "scan_off.png"
    scan_region = (1249, 294, 237, 222)
    brightness_region = (1351, 394, 37, 20)

  # 버튼 클릭
  success, _ = img_search_utils.searchImg(
    img_name,
    beforeDelay=0.5, afterDelay=0.5,
    _region=scan_region
  )
  if not success:
    return False, {"message": "버튼 클릭 실패"}

  # 밝기로 활성화 상태 재확인
  success, _ = img_search_utils.check_brightness(
    brightness_region, threshold=67, justChk=True
  )
  if not success:
    return False, {"message": "재확인 실패"}
  
  escKey()
  time.sleep(1)

  return True, {"action": "sleep", "message": "스캔 설정 완료"}

@trace_step
def scan_attack(sio, data, btn_name, character_name, handle):
  keyboard('\\')
  time.sleep(0.5)

  return True, {"action": "sleep", "message": "스캔공격 완료"}

@trace_step
def guild_ink(sio, data,btn_name, character_name, handle):
  coord=data
  cnt=data[4]
  name=character_name

  keyboard('7') #귀환
  success, _ = img_search_utils.searchImg(
    'chk.png', beforeDelay=5, afterDelay=0.5,
    justChk=True, chkCnt=10,
    _region=(498, 710, 223, 226)
  )

  randMove(385,335,50,50,1)
  amount=random_position(9,3)
  mouseWheel(-amount)

  success, _ = img_search_utils.searchImg('guild_ink_store.png',beforeDelay=1, afterDelay=5, _region=(340,245,200,300))
  if not success: 
    randMove(385,335,50,50,1)
    amount=random_position(9,3)
    mouseWheel(-amount)
    success, _ = img_search_utils.searchImg('guild_ink_store.png',beforeDelay=1, afterDelay=5, _region=(340,245,200,300))
    if not success:
      return False, {"message": "혈맹상인 실패"} 

  success, _ = img_search_utils.searchImg('guild_others.png',beforeDelay=0, afterDelay=0.5, chkCnt=15, _region=(487, 203, 239, 226))
  if not success:
    return False, {"message": "기타 클릭 실패"} 
  randClick(385,825,10,10,1)  #목록 변경

  success, _ = img_search_utils.searchImg('guild_ink.png',beforeDelay=0, afterDelay=0.5, _region=(360, 350, 300, 450))
  if not success:
    return False, {"message": "잉크 클릭 실패"} 
  randClick(740,825,10,10,1)  #+10
  randClick(1450,825,50,10,1) #구매결정
  img_search_utils.searchImg(
    'confirm.png', beforeDelay=0, afterDelay=1,
    chkCnt=2, _region=(920, 580, 300, 200)
  )
  escKey()
  time.sleep(0.5)
  for i in range(2):
    randMove(385,335,50,50,1)
    amount=random_position(9,3)
    mouseWheel(amount)

  result=normalHunting(sio, data, btn_name, character_name, handle)
  return result

def split_dungeon_time_cards(image, category, folder):
  import base64
  from pathlib import Path

  # 카드 높이 144px + 구분선 간격을 포함한 실제 행 간격.
  pitch = 151.5
  count = round(image.height / pitch)
  if not 1 <= count <= 20 or abs(image.height - count*pitch) > 8:
    raise ValueError(f"{category} 던전 카드 높이 불일치: {image.height}")

  boundaries = [0] + [round(i*pitch - 3) for i in range(1, count)] + [image.height]
  cards = []
  for index, (top, bottom) in enumerate(zip(boundaries, boundaries[1:]), 1):
    path = Path(folder) / f"{category}_{index:02d}.jpg"
    image.crop((0, top, image.width, bottom)).save(path, quality=93, subsampling=0)
    cards.append(base64.b64encode(path.read_bytes()).decode("ascii"))
  log_event("dungeon_time_chk", "SPLIT", "SUCCESS", category=category,
            count=count, height=image.height, boundaries=boundaries)
  return cards


@trace_step
def dungeon_time_chk(sio, data,btn_name, character_name, handle):
  coord = data
  charging = data[4]
  name = character_name

  keyboard("`") #던전
  success, _ = img_search_utils.searchImg(
    'dugeon_chk.png', beforeDelay=1, afterDelay=0,
    chkCnt=2, justChk=True, _region=(1349, 95, 264, 242)
  )
  if not success:
    return False, {"message": "던전메뉴 진입 실패"}

  import os
  import cv2
  import numpy as np
  from PIL import ImageGrab
  import utils

  x, y, width, height = (350, 320, 565, 485)
  captured_at = datetime.now()
  timestamp = captured_at.strftime("%Y%m%d_%H%M%S_%f")
  folder = utils.file_path(timestamp, "logs", "dungeon_time")
  os.makedirs(folder, exist_ok=True)

  def capture_and_merge(category, count):
    frames = []
    for index in range(count):
      if index:
        randMove(770,640,50,50,0.5)
        amount=random_position(8,3)
        mouseWheel(-amount)
        time.sleep(0.5)

      image = ImageGrab.grab((x, y, x+width, y+height))
      image.save(os.path.join(folder, f"{category}_capture_{index+1}.png"))
      frames.append(np.asarray(image.convert("RGB")))

    merged = frames[0]
    for index in range(1, len(frames)):
      previous = frames[index-1]
      current = frames[index]
      # Compare the left-side artwork, excluding changing time text.
      left = cv2.cvtColor(previous[:, 8:width//2], cv2.COLOR_RGB2GRAY)
      right = cv2.cvtColor(current[:, 8:width//2], cv2.COLOR_RGB2GRAY)
      strip = right[12:72]
      scores = cv2.matchTemplate(left[12:], strip, cv2.TM_CCOEFF_NORMED)
      _, score, _, location = cv2.minMaxLoc(scores)
      shift = location[1]
      overlap = height-shift
      log_event("dungeon_time_chk", "MERGE", "MATCHED" if score >= 0.85 else "FAILED",
                category=category, capture=index+1, overlap=overlap, confidence=round(score, 3))
      if score < 0.85:
        return False, {"message": f"{category} 던전 시간 이미지 병합 실패"}

      if shift:
        merged = np.concatenate((merged, current[overlap:]), axis=0)

    from PIL import Image
    path = os.path.join(folder, f"{category}_merged.png")
    image = Image.fromarray(merged)
    image.save(path)
    log_event("dungeon_time_chk", "MERGE", "SAVED", category=category, path=path)
    try:
      cards = split_dungeon_time_cards(image, category, folder)
    except ValueError as exc:
      log_event("dungeon_time_chk", "SPLIT", "FAILED", category=category, error=str(exc))
      return False, {"message": str(exc)}
    return True, cards

  try:
    success, normal = capture_and_merge("normal", 5)
    if not success:
      return False, normal

    success, _ = img_search_utils.searchImg(
      'world_dun_btn.png', beforeDelay=1, afterDelay=1,
      _region=(466, 171, 238, 225)
    )
    if not success:
      return False, {"message": "월드 클릭 실패"}

    success, world = capture_and_merge("world", 2)
    if not success:
      return False, world

    size = sum(len(card) for card in normal + world)
    if size > 900000:
      log_event("dungeon_time_chk", "UPLOAD", "FAILED", reason="PAYLOAD_TOO_LARGE", bytes=size)
      return False, {"message": "던전 시간 이미지 전송 용량 초과"}

    payload = {"name": name, "captured_at": captured_at.isoformat(timespec="seconds"),
               "normal": normal, "world": world}
    log_event("dungeon_time_chk", "UPLOAD", "START", normal=len(normal), world=len(world), bytes=size)
    from socketio.exceptions import TimeoutError
    try:
      ack = sio.call("dungeon_time", payload, timeout=10)
    except TimeoutError:
      log_event("dungeon_time_chk", "UPLOAD", "FAILED", reason="ACK_TIMEOUT")
      return False, {"message": "던전 시간 서버 응답 없음"}
    if not isinstance(ack, dict) or ack.get("ok") is not True:
      message = ack.get("error", "던전 시간 서버 저장 실패") if isinstance(ack, dict) else "던전 시간 서버 저장 실패"
      log_event("dungeon_time_chk", "UPLOAD", "FAILED", reason=message)
      return False, {"message": message}

    log_event("dungeon_time_chk", "UPLOAD", "SUCCESS", normal=len(normal), world=len(world), bytes=size)
    return True, {"action": "sleep", "message": "던전 시간 저장 완료"}
  finally:
    escKey()
    time.sleep(0.5)
