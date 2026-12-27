import win32gui
import button_func
from screen_recorder import start_recording, stop_recording
import img_search_utils
import waking_from_sleep 
from go_to_sleep import go_to_sleep_and_huntingChk
import copy
import logging
from itertools import count
from log_context import set_context, clear_context
import random
import serial_comm
import get_account
import time

ERR_MSG = 0
STATUS_MSG = 1

# 자체 이동/사냥 또는 초기화를 수행하는 루틴은 사냥 복구 생략
_NO_HUNTING_RECOVERY = (
  button_func.normalHunting,
  button_func.dungeon,
  button_func.go_home,
  button_func.reset,
  button_func.event_store,
  button_func.unparty,
  button_func.party_dungeon,
  button_func.guild_house,
  button_func.raid,
  button_func.move_window,
)

# 프로그램 실행 중 캐릭터별 작업 ID (재시작하면 1부터 시작)
_run_counter = count(1)

def mainLoop(sio, btn_func, func_data, id_handle, btn_name):
  rooms = ['R02', 'R03', 'R04', 'R05', 'R06', 'R07','R08', 'R09', 'R10', 'R11', 'R12', 'R13', 'R14', 'R15', 'R17', 'R18', 'R19', 'R20', 'R21', 'R22', 'R23']

  try:
    get_account.minimize_other_windows()
    time.sleep(0.5)
    serial_comm.startClick(0, 0, 0, 0, 0) #마우스 정렬
    for character_name, handle in id_handle:
      run_id = next(_run_counter)
      set_context(run_id, character_name, handle, btn_name)

      logging.info(
        "run=%s char=%s handle=%s routine=%s event=START",
        run_id, character_name, handle, btn_name
      )

      recording = None
      result = "UNKNOWN"
      history_message = ""

      try:
        if not win32gui.IsWindow(handle):
          result = "INVALID_WINDOW"
          history_message = "윈도우 없음"
          print("핸들 없음", handle)
          sio.emit("logEvent", ["윈도우 없음", character_name, ERR_MSG])
          continue

        sio.emit("logEvent", [f"{btn_name} 시작", character_name, STATUS_MSG])

        # 윈도우 앞으로 가져오기
        success, message = get_account.getWindow(handle)
        if not success:
          result = "WINDOW_ACTIVATION_FAILED"
          history_message = str(message)
          sio.emit("logEvent", [message, character_name, ERR_MSG])
          continue

        recording = start_recording(character_name, run_id)

        # 절전 해제 및 상태 복구
        if btn_name not in ("status_check_button", "임시"):
          success, message = waking_from_sleep.wake_and_recover(
            2, restart_hunting=(btn_func not in _NO_HUNTING_RECOVERY)
          )

          if not success:
            result = "WAKE_FAILED"
            history_message = str(message)
            sio.emit("logEvent", [message, character_name, ERR_MSG])
            continue

        # 버튼 루틴 실행
        if len(func_data) != 5:
          result = "INVALID_DATA"
          history_message = "데이터 인덱스 에러"
          sio.emit("logEvent", ["데이터 인덱스 에러", character_name, ERR_MSG])
          continue

        func_data_copy = copy.deepcopy(func_data)

        if btn_name == "오만1층":
          if not rooms:
            raise RuntimeError("남은 목적지 없음")

          room = random.choice(rooms)
          rooms.remove(room)
          func_data_copy.append(room)

        success, data = btn_func(
          sio, func_data_copy, btn_name, character_name, handle
        )

        # 루틴 실패
        if not success:
          result = "ROUTINE_FAILED"
          history_message = str(data["message"])
          sio.emit("logEvent", [data["message"], character_name, ERR_MSG])
          continue

        # 절전 모드 및 성공 이후의 처리
        action = data["action"]
        message = data["message"]

        if action == "sleep":
          sleep_success, sleep_message = go_to_sleep_and_huntingChk(
            btn_name, character_name, sio
          )
          result = "SUCCESS" if sleep_success else "SLEEP_FAILED"
          history_message = str(sleep_message)

        elif action == "status":
          sio.emit("logEvent", [f"{message} 완료", character_name, STATUS_MSG])
          result = "SUCCESS"
          history_message = str(message)

        elif action == "skip":
          result = "SKIPPED"
          history_message = str(message)

        else:
          raise ValueError(f"알 수 없는 루틴 처리 방식: {action}")

      except Exception as e:
        result = "EXCEPTION"
        history_message = str(e)
        logging.exception(
          "run=%s char=%s routine=%s event=ERROR",
          run_id, character_name, btn_name
        )
        sio.emit("logEvent", [f"루틴 실행 오류: {e}", character_name, ERR_MSG])
        continue

      finally:
        if result in (
          "WINDOW_ACTIVATION_FAILED",
          "WAKE_FAILED",
          "ROUTINE_FAILED",
          "SLEEP_FAILED",
          "EXCEPTION"
        ):
          img_search_utils.capture_failure(character_name, run_id)

        stop_recording(recording, run_id, result)

        try:
          sio.emit("execution_result", {
            "button_name": btn_name,
            "character_name": str(character_name),
            "result": result,
            "message": history_message
          })
        except Exception:
          logging.exception("실행 이력 전송 실패: %s / %s", btn_name, character_name)

        logging.info("run=%s event=END result=%s", run_id, result)
        clear_context()

  finally:
    sio.emit("task_finished", btn_name)
