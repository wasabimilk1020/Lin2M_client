import win32gui
import img_search_utils
from waking_from_sleep import waking_from_sleep_and_deathChk
from go_to_sleep import go_to_sleep_and_huntingChk
import copy
import logging
from itertools import count
from log_context import set_context, clear_context

ERR_MSG = 0
STATUS_MSG = 1

# 프로그램 실행 중 캐릭터별 작업 ID (재시작하면 1부터 시작)
_run_counter = count(1)

def mainLoop(sio, btn_func, func_data, id_handle, btn_name):
  try:
    for character_name, handle in id_handle:
      run_id = next(_run_counter)
      set_context(run_id, character_name, handle, btn_name)

      logging.info(
        "run=%s char=%s handle=%s routine=%s event=START",
        run_id, character_name, handle, btn_name
      )

      result = "UNKNOWN"

      try:
        if not win32gui.IsWindow(handle):
          result = "INVALID_WINDOW"
          print("핸들 없음", handle)
          sio.emit("logEvent", ["윈도우 없음", character_name, ERR_MSG])
          continue

        sio.emit("logEvent", [f"{btn_name} 시작", character_name, STATUS_MSG])

        # 윈도우 앞으로 가져오기
        success, message = img_search_utils.getWindow(handle)
        if not success:
          result = "WINDOW_ACTIVATION_FAILED"
          sio.emit("logEvent", [message, character_name, ERR_MSG])
          continue

        # 절전 해제 및 사망 체크
        if btn_name not in ("status_check_button", "임시"):
          sleep_time = 0 if btn_name == "파티초대" else 2
          success, message = waking_from_sleep_and_deathChk(btn_name, sleep_time)
          if not success:
            result = "WAKE_FAILED"
            sio.emit("logEvent", [message, character_name, ERR_MSG])
            continue

        # 버튼 루틴 실행
        if len(func_data) != 5:
          result = "INVALID_DATA"
          sio.emit("logEvent", ["데이터 인덱스 에러", character_name, ERR_MSG])
          continue

        func_data_copy = copy.deepcopy(func_data)
        success, data = btn_func(
          sio, func_data_copy, btn_name, character_name, handle
        )

        # 루틴 실패
        if not success:
          result = "ROUTINE_FAILED"
          sio.emit("logEvent", [data["message"], character_name, ERR_MSG])
          continue

        # 절전 모드 및 성공 이후의 처리
        action = data["action"]
        message = data["message"]

        if action == "sleep":
          sleep_success, _ = go_to_sleep_and_huntingChk(
            btn_name, character_name, sio
          )
          result = "SUCCESS" if sleep_success else "SLEEP_FAILED"

        elif action == "status":
          sio.emit("logEvent", [f"{message} 완료", character_name, STATUS_MSG])
          result = "SUCCESS"

        elif action == "skip":
          result = "SKIPPED"

        else:
          raise ValueError(f"알 수 없는 루틴 처리 방식: {action}")

      except Exception as e:
        result = "EXCEPTION"
        logging.exception(
          "run=%s char=%s routine=%s event=ERROR",
          run_id, character_name, btn_name
        )
        sio.emit("logEvent", [f"루틴 실행 오류: {e}", character_name, ERR_MSG])
        continue

      finally:
        # 실패 또는 예외 발생 시 화면 캡처
        if result in (
          "WINDOW_ACTIVATION_FAILED",
          "WAKE_FAILED",
          "ROUTINE_FAILED",
          "SLEEP_FAILED",
          "EXCEPTION"
        ):
          img_search_utils.capture_failure(character_name, run_id)

        logging.info("run=%s event=END result=%s", run_id, result)
        clear_context()

  finally:
    sio.emit("task_finished", btn_name)
