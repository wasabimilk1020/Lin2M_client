from cProfile import run
from serial import win32
import os
import socketio
import datetime
import threading
import time
from mainloop import mainLoop
from screen_recorder import delete_screenshot_files
from debug_cleanup import cleanup_debug_folders
import button_func
import queue
import hashlib
import base64
import get_account
import serial_comm
import json
import logging
from logging.handlers import TimedRotatingFileHandler
import sys
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "computer_restart"))
import computer_restart
import game_exe
import img_search_utils
import utils
import re
import code_update

# 로컬 상세 로그 파일 추가 (서버 알림과 별도)
log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
os.makedirs(log_dir, exist_ok=True)
file_handler = TimedRotatingFileHandler(
  os.path.join(log_dir, "client.log"),
  when="midnight",
  interval=1,
  backupCount=7,
  encoding="utf-8"
)
file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
logger = logging.getLogger()
logger.setLevel(logging.INFO)
logger.addHandler(file_handler)
logging.info("event=CLIENT_START")

character_list={}
  
# 작업 큐 생성
task_queue = queue.Queue()

# 작업 처리 스레드 함수
def process_tasks():
  last_cleanup_date = None
  while True:
    try:
      today = datetime.date.today()
      if today != last_cleanup_date:
        last_cleanup_date = today
        cleanup_debug_folders()

      # 큐에서 작업 가져오기
      task = task_queue.get(timeout=10)
      if task is None:
        break  # None이 들어오면 스레드 종료
      print("클라이언트 메인루프 시작")
      # 작업 실행
      func, args = task
      logging.info("step=task_queue event=START func=%s pending=%s", func.__name__, task_queue.qsize())
      func(*args)
      logging.info("step=task_queue event=END result=COMPLETED func=%s", func.__name__)
    except queue.Empty:
      continue  # 작업이 없으면 다시 대기
    except Exception as e:
      logging.exception("step=task_queue event=ERROR")
      print(f"Error processing task: {e}")
    
# 작업 처리 스레드 시작
worker_thread = threading.Thread(target=process_tasks, daemon=True)
worker_thread.start()

#웹소켓 통신
sio = socketio.Client()

@sio.event
def connect():
  global last_pong_time
  global character_list

  print('connection established')
  last_pong_time = time.time()

  if serial_comm.ser is None or not serial_comm.ser.is_open:
    try:
      serial_comm.connect_serial()
    except Exception as e:
      logging.error(f"시리얼 연결 실패: {e}")

@sio.event
def disconnect():
  global last_pong_time

  last_pong_time = None

  if serial_comm.ser is not None and serial_comm.ser.is_open:
    try:
      serial_comm.close_serial()
    except Exception as e:
      logging.error(f"시리얼 연결 종료 실패: {e}")

@sio.event
def reqAccount(data):
  global character_list   
  try:
    account_result = get_account.get_account_list(sio)
    # get_account.py는 수정 대상이 아니므로 기존 dict 반환도 지원
    if isinstance(account_result, dict):
      success, result = True, account_result
    elif (isinstance(account_result, tuple) and len(account_result) == 2
          and isinstance(account_result[0], bool)):
      success, result = account_result
    else:
      raise TypeError("get_account_list 반환값 형식 오류")
    if success and not isinstance(result, dict):
      raise TypeError("캐릭터 목록은 dict여야 함")
  except Exception:
    logging.exception("step=reqAccount event=ERROR")
    raise

  if success:
    character_list = result
    sio.emit("revAccount", character_list)
  else:
    print(result)

#이렇게 일일이 버튼을 맵핑시켜주는게 아니라 버튼 생성하면 저절로 처리되도록 만들고 싶은데...
button_mapping={
  "status_check_button":button_func.statusChk,  
  "사냥":button_func.normalHunting,
  "격전의섬":button_func.dungeon,
  "파괴된성채":button_func.dungeon,
  "크루마탑":button_func.dungeon,
  "안타라스":button_func.dungeon,
  "상아탑":button_func.dungeon,
  "여명의사원":button_func.dungeon,
  "운디네사원":button_func.dungeon,
  "오만1층":button_func.dungeon,
  "이벤트던전":button_func.dungeon,
  "데일리":button_func.daily,
  "혈맹":button_func.guild,
  "상점":button_func.store,
  "우편":button_func.postBox,
  "시즌패스":button_func.seasonpass,
  "아이템분해":button_func.decomposeItem,
  "스킬북분해":button_func.decomposeBook,
  "아이템삭제":button_func.itemDelete,
  "일괄사용":button_func.useItem,
  "사망체크":button_func.deathChk,
  "신탁서":button_func.paper,
  "이벤트상점":button_func.event_store,
  "아가시온":button_func.agasion,
  "일반분해ON":button_func.switch_get_item,
  "일반분해OFF":button_func.switch_get_item,
  "고급분해ON":button_func.switch_get_item,
  "고급분해OFF":button_func.switch_get_item,
  "희귀분해ON":button_func.switch_get_item,
  "희귀분해OFF":button_func.switch_get_item,
  "40M":button_func.fourty,
  "제한없음":button_func.unlimit,
  # "바람":button_func.decomposeItem,
  # "불":button_func.decomposeItem,
  # "물":button_func.decomposeItem,
  "다이아":button_func.showDiamond,
  "제작":button_func.make_item,
  "파던입장":button_func.party_dun_entry,
  "파티해제":button_func.unparty,
  "귀환":button_func.go_home,
  "봉인사원":button_func.party_dungeon,
  "카이트해적":button_func.party_dungeon,
  "네뷸라이트":button_func.party_dungeon,
  "회색제단":button_func.party_dungeon,
  "최후정원":button_func.party_dungeon,
  "케트라":button_func.party_dungeon,
  "클래스합성":button_func.class_add,
  "아가합성":button_func.aga_add,
  "거래소":button_func.item_exchange,
  "재등록":button_func.re_exchange,
  "정산":button_func.get_exchange,
  "마력잉크":button_func.magic_ink,
  "창정렬":button_func.move_window,
  "실행광고":button_func.gameExe_adRemove,
  "상자열기":button_func.open_box,
  "힐OFF":button_func.heal,
  "힐ON":button_func.heal,
  "펫가호":button_func.petGaho,
  "초기화":button_func.reset,
  "아지트":button_func.guild_house,
  "여왕개미":button_func.raid,
  "크루마":button_func.raid,
  "수스켑터":button_func.raid,
  "드래곤":button_func.raid,
  "스캔ON":button_func.scan,
  "스캔OFF":button_func.scan,
  "스캔공격":button_func.scan_attack,


}

@sio.event
def button_schedule(data):  #data={"버튼이름":[데이터],"character_list":{"아이디1":핸들 값1,"아이디2":핸들 값2}}
  #global 변수 character_list

  # character_list를 제외한 키가 버튼 이름
  button_name = next((key for key in data if key != "character_list"), None)

  if button_name is None:
    print("버튼 이름 없음")
    return
  
  func_data = data[button_name]
  if len(func_data) != 5:
    print("데이터 개수 오류")
    return
  
  # 대상 캐릭터 목록
  selected = data.get("character_list", {})
  if selected == {}:
    id_handle = list(character_list.items())
  else:
    id_handle = list(selected.items())

  # 버튼에 해당하는 함수 가져오기
  print("버튼이름:", button_name)
  btn_func = button_mapping[button_func.dungeon_base_name(button_name)]
  # mainLoop 호출을 큐에 추가
  task_queue.put((mainLoop, (sio, btn_func, func_data, id_handle, button_name)))

@sio.event
def recvImage(data):
  img=data[0]
  hash_value=data[1]
  file_name=data[2]
  calculated_hash = hashlib.sha256(img.encode("utf-8")).hexdigest()

  full_path=utils.file_path(f"{file_name}","image_files")  #file, folder, sub_folder

  # 해시 확인
  if hash_value==calculated_hash: 
    image_data = base64.b64decode(img)
    # 파일로 저장
    with open(full_path, "wb") as f:
      f.write(image_data)
    for name in character_list.keys():
      sio.emit("logEvent",["이미지 저장", name, 1]) 
  else:
    print("데이터가 손상되었거나 무결성 검증 실패!")

@sio.event
def reboot_computer(data):  #data={'days': 'WED', 'time': '07:00'}
  computer_restart.run_bat_as_admin(data)

@sio.event
def game_start(data):
  game_exe.start_game()

@sio.event
def update_code(data):
  code_update.run_git_update()

@sio.event
def delete_screenshots(data):
  delete_screenshot_files()

#client_config.json에서 클라이언트 설정
cfg=utils.load_json("client_config.json","config_json")

server_url = cfg["server_url"]
computer_id = cfg["computer_id"]

# 서버 명령을 받기 전에 이동 모델과 참조 데이터를 준비한다.
print("이동 시스템 초기화 시작", flush=True)
nav_started = time.perf_counter()
try:
  from waypoint_navigation.waypoint_click_route import initialize_navigation
  initialize_navigation()
  logging.info("event=NAVIGATION_READY elapsed=%.2fs", time.perf_counter() - nav_started)
  print(f"이동 시스템 초기화 완료: {time.perf_counter() - nav_started:.2f}초", flush=True)
except Exception as exc:
  logging.exception("event=NAVIGATION_INIT_FAILED")
  print(f"이동 시스템 초기화 실패: {exc}", flush=True)

sio.connect(f"{server_url}?computer_id={computer_id}", wait_timeout=10)

sio.wait()

# 그냥 사냥터나 던전으로 이동하게 하지 말고 무조건 스케쥴 사용해서 이동하도록 하자. (이렇게 했을 때 막피 당하면?)
# 노가다 작업 현재로서는 장신구 강화 같은 것 자동화
# 이동 안되는 곳 네비게이션 제작.
# 아인하사드 체크 후 먹는 루틴 혹은 무조건 그냥 먹게?
# 절전모드 시 스케쥴 중인대도 사냥 중으로 뜨는 현상. 큰 문제는 아닌데 일단 그냥 두자.
# 파티해제 클릭 (이게 제대로 안되면 해제 되었는지 확인을 해 주어야 할듯.)
# 상점 광고 체크. 클릭으로 바꾸는대 광고가 떳는지를 체크하게 하고 클릭이 됬는지를 체크 하도록 만들어야 함.
