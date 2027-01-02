import os
import sys
import threading
import logging
from log_context import configure_logging, log_event, trace_step, set_client_id

configure_logging(os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs"))
log_event("client", "START")

_original_excepthook = sys.excepthook
_original_thread_excepthook = threading.excepthook


def log_uncaught_exception(exc_type, exc_value, traceback):
  if not issubclass(exc_type, (SystemExit, KeyboardInterrupt)):
    log_event("client", "UNCAUGHT_EXCEPTION", "EXCEPTION", logging.ERROR,
              error_type=exc_type.__name__, error=str(exc_value),
              exc_info=(exc_type, exc_value, traceback))
  _original_excepthook(exc_type, exc_value, traceback)


def log_uncaught_thread_exception(args):
  if not issubclass(args.exc_type, (SystemExit, KeyboardInterrupt)):
    log_event("client", "UNCAUGHT_THREAD_EXCEPTION", "EXCEPTION", logging.ERROR,
              thread=args.thread.name if args.thread else None,
              error_type=args.exc_type.__name__, error=str(args.exc_value),
              exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
  _original_thread_excepthook(args)


sys.excepthook = log_uncaught_exception
threading.excepthook = log_uncaught_thread_exception

from cProfile import run
from serial import win32
import socketio
import datetime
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
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "computer_restart"))
import computer_restart
import game_exe
import img_search_utils
import utils
import re
import code_update

character_list={}
  
# 작업 큐 생성
task_queue = queue.Queue()

# 작업 처리 스레드 함수
def process_tasks():
  last_cleanup_date = None
  while True:
    func_name = routine = None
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
      routine = args[-1] if func is mainLoop else None
      func_name = func.__name__
      log_event("task_queue", "START", func=func_name,
                button_name=routine, pending=task_queue.qsize())
      started = time.perf_counter()
      func(*args)
      log_event("task_queue", "END", "COMPLETED", func=func_name,
                button_name=routine, elapsed_ms=round((time.perf_counter()-started)*1000, 1))
    except queue.Empty:
      continue  # 작업이 없으면 다시 대기
    except Exception as e:
      log_event("task_queue", "END", "EXCEPTION", logging.ERROR,
                func=func_name, button_name=routine, error=str(e),
                error_type=type(e).__name__, exc_info=True)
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

  log_event("socket", "CONNECTED", "SUCCESS")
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
  log_event("socket", "DISCONNECTED")

  if serial_comm.ser is not None and serial_comm.ser.is_open:
    try:
      serial_comm.close_serial()
    except Exception as e:
      logging.error(f"시리얼 연결 종료 실패: {e}")

@sio.event
@trace_step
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
    log_event("reqAccount", "RESULT", "SUCCESS", count=len(character_list))
  else:
    log_event("reqAccount", "RESULT", "FAILED", reason=str(result))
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
  "일반분해ON":button_func.set_decomposeItem,
  "일반분해OFF":button_func.set_decomposeItem,
  "고급분해ON":button_func.set_decomposeItem,
  "고급분해OFF":button_func.set_decomposeItem,
  "희귀분해ON":button_func.set_decomposeItem,
  "희귀분해OFF":button_func.set_decomposeItem,
  "스킬분해ON":button_func.set_decomposeBook,
  "스킬분해OFF":button_func.set_decomposeBook,
  "40M":button_func.fourty,
  "제한없음":button_func.unlimit,
  # "바람":button_func.switch_ring,
  # "불":button_func.switch_ring,
  # "물":button_func.switch_ring,
  "다이아":button_func.showDiamond,
  "제작":button_func.make_item,
  "파던입장":button_func.party_dun_entry,
  "파티해제":button_func.unparty,
  "귀환":button_func.go_home,
  "파티던전":button_func.party_dungeon,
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
  "혈맹잉크":button_func.guild_ink,
  "던전시간":button_func.dungeon_time_chk,


}

@sio.event
@trace_step
def button_schedule(data):  #data={"버튼이름":[데이터],"character_list":{"아이디1":핸들 값1,"아이디2":핸들 값2}}
  #global 변수 character_list

  # character_list를 제외한 키가 버튼 이름
  button_name = next((key for key in data if key != "character_list"), None)

  if button_name is None:
    log_event("button_schedule", "REJECTED", "INVALID_DATA", logging.WARNING, reason="missing_button_name")
    print("버튼 이름 없음")
    return
  
  func_data = data[button_name]
  if len(func_data) != 5:
    log_event("button_schedule", "REJECTED", "INVALID_DATA", logging.WARNING,
              button_name=button_name, reason="invalid_data_length", length=len(func_data))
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
  try:
    btn_func = button_mapping[button_func.dungeon_base_name(button_name)]
  except KeyError:
    log_event("button_schedule", "REJECTED", "UNKNOWN_BUTTON", logging.ERROR,
              button_name=button_name)
    raise
  # mainLoop 호출을 큐에 추가
  log_event("button_schedule", "ENQUEUE", "ACCEPTED", button_name=button_name,
            func=btn_func.__name__, targets=[str(name) for name, _ in id_handle],
            all_characters=selected == {}, data=func_data)
  task_queue.put((mainLoop, (sio, btn_func, func_data, id_handle, button_name)))

@sio.event
@trace_step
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
    log_event("recvImage", "VERIFY", "SAVED", file_name=file_name)
  else:
    log_event("recvImage", "VERIFY", "HASH_MISMATCH", logging.WARNING, file_name=file_name)
    print("데이터가 손상되었거나 무결성 검증 실패!")

@sio.event
@trace_step
def reboot_computer(data):  #data={'days': 'WED', 'time': '07:00'}
  computer_restart.run_bat_as_admin(data)

@sio.event
@trace_step
def game_start(data):
  game_exe.start_game()

@sio.event
@trace_step
def update_code(data):
  code_update.run_git_update()

@sio.event
@trace_step
def delete_screenshots(data):
  delete_screenshot_files()

#client_config.json에서 클라이언트 설정
cfg=utils.load_json("client_config.json","config_json")

server_url = cfg["server_url"]
computer_id = cfg["computer_id"]
set_client_id(computer_id)
log_event("client", "CONFIG_READY")

# 서버 명령을 받기 전에 이동 모델과 참조 데이터를 준비한다.
log_event("navigation_init", "START")
print("이동 시스템 초기화 시작", flush=True)
nav_started = time.perf_counter()
try:
  from waypoint_navigation.waypoint_click_route import initialize_navigation
  initialize_navigation()
  log_event("navigation_init", "END", "READY", elapsed_ms=round((time.perf_counter()-nav_started)*1000, 1))
  print(f"이동 시스템 초기화 완료: {time.perf_counter() - nav_started:.2f}초", flush=True)
except Exception as exc:
  log_event("navigation_init", "END", "FAILED", logging.ERROR,
            error_type=type(exc).__name__, error=str(exc), exc_info=True)
  print(f"이동 시스템 초기화 실패: {exc}", flush=True)

log_event("socket", "CONNECT_START", computer_id=computer_id)
try:
  sio.connect(f"{server_url}?computer_id={computer_id}", wait_timeout=10)
except Exception as exc:
  log_event("socket", "CONNECT_END", "FAILED", logging.ERROR,
            error_type=type(exc).__name__, error=str(exc), exc_info=True)
  raise

sio.wait()

# 그냥 사냥터나 던전으로 이동하게 하지 말고 무조건 스케쥴 사용해서 이동하도록 하자. (이렇게 했을 때 막피 당하면?)
# 노가다 작업 현재로서는 장신구 강화 같은 것 자동화
# 이동 안되는 곳 네비게이션 제작.
# 아인하사드 체크 후 먹는 루틴 혹은 무조건 그냥 먹게?
# 절전모드 시 스케쥴 중인대도 사냥 중으로 뜨는 현상. 큰 문제는 아닌데 일단 그냥 두자.
# 파티해제 클릭 (이게 제대로 안되면 해제 되었는지 확인을 해 주어야 할듯.)
# 상점 광고 체크. 클릭으로 바꾸는대 광고가 떳는지를 체크하게 하고 클릭이 됬는지를 체크 하도록 만들어야 함.
