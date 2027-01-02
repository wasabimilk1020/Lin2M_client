import win32gui
import button_func
from screen_recorder import start_recording, stop_recording
import img_search_utils
import waking_from_sleep 
from go_to_sleep import go_to_sleep_and_huntingChk
import copy
import logging
from itertools import count
from log_context import set_context, clear_context, log_event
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

_WORLD_RECOVERY_DUNGEON = "오만1층"
_OMAN_ROOMS = {
  "오만1층": ['R02', 'R03', 'R04', 'R05', 'R06', 'R07','R08', 'R09', 'R10', 'R11', 'R12', 'R13', 'R14', 'R15', 'R17', 'R18', 'R19', 'R20', 'R21', 'R22', 'R23'],
}


def recover_schedule_failure(sio, failure, character_name, handle, run_id):
  if not isinstance(failure, dict) or failure.get("retry") is not True:
    return False, failure
  if failure.get("message") != "스케쥴 시작 실패":
    return False, failure

  img_search_utils.searchImg(
    "schedule_failure_msg.png", beforeDelay=0, afterDelay=1,
    _region=(1178, 723, 224, 224)
  )
  match_list = ["full_inven.png", "world_schedule_chk.png", "none_weapon.png"]
  reasons = {
    "full_inven.png": "INVENTORY_FULL",
    "world_schedule_chk.png": "WORLD_DUNGEON",
    "none_weapon.png": "NO_WEAPON",
  }

  found, match_data = img_search_utils.img_matchTemplate(
    match_list, 1240, 655, 400, 200,
    chk_cnt=2, gray=True, find_all=False
  )
  if not found:
    log_event("schedule_recovery", "END", "UNRECOGNIZED")
    return False, failure

  reason = reasons[match_data[0]]

  log_event("schedule_recovery", "START", reason=reason)
  img_search_utils.capture_failure(character_name, run_id)
  recovery_data = [0, 0, 0, 0, 0]

  success, data = button_func.reset(
    sio, recovery_data, "초기화", character_name, handle
  )
  log_event("schedule_recovery", "RESET", "SUCCESS" if success else "FAILED",
            reason=reason)
  if not success:
    return False, data

  if reason == "WORLD_DUNGEON":
    dungeon_name = _WORLD_RECOVERY_DUNGEON
    rooms = _OMAN_ROOMS.get(dungeon_name)
    if not rooms:
      return False, {"message": f"{dungeon_name} 복구 목적지 없음"}

    room = random.choice(rooms)
    recovery_data.append(room)
    log_event("schedule_recovery", "DESTINATION_SELECTED",
              dungeon_name=dungeon_name, goal=room)
    success, data = button_func.dungeon(
      sio, recovery_data, dungeon_name, character_name, handle
    )
  elif reason == "NO_WEAPON":
    success, _ = img_search_utils.searchImg(
      "death_cross.png", beforeDelay=0, afterDelay=1,
      _region=(1046, 97, 233, 230)
    )
    if not success:
      log_event("schedule_recovery", "WEAPON_RECOVERY", "FAILED",
                reason=reason, step_name="death_cross")
      return False, {"message": "사망 복구 메뉴 클릭 실패"}

    serial_comm.randClick(470, 340, 20, 20, 0.5)
    serial_comm.randClick(527, 678, 10, 10, 1)
    success, _ = img_search_utils.searchImg(
      "confirm.png", beforeDelay=0, afterDelay=1,
      chkCnt=2, _region=(920, 580, 300, 200)
    )
    log_event("schedule_recovery", "WEAPON_RECOVERY", "SUCCESS" if success else "FAILED",
              reason=reason)
    if not success:
      return False, {"message": "무기 복구 확인 실패"}

    serial_comm.escKey()
    time.sleep(0.5)

    success, data = button_func.normalHunting(
      sio, recovery_data, "사냥", character_name, handle
    )
  else:
    success, data = button_func.decomposeItem(
      sio, recovery_data, "아이템분해", character_name, handle
    )
    log_event("schedule_recovery", "DECOMPOSE", "SUCCESS" if success else "FAILED",
              reason=reason)
    if not success:
      return False, data

    serial_comm.escKey()
    time.sleep(0.5)

    success, data = button_func.normalHunting(
      sio, recovery_data, "사냥", character_name, handle
    )
  log_event("schedule_recovery", "END", "SUCCESS" if success else "FAILED",
            reason=reason, attempts=1)
  return success, data


def mainLoop(sio, btn_func, func_data, id_handle, btn_name):
  rooms = list(_OMAN_ROOMS.get(btn_name, []))

  log_event("mainLoop", "BATCH_START", button_name=btn_name,
            func=btn_func.__name__, character_count=len(id_handle))
  stage = "batch_prepare"
  batch_result = "COMPLETED"
  try:
    get_account.minimize_other_windows()
    time.sleep(0.5)
    serial_comm.startClick(0, 0, 0, 0, 0) #마우스 정렬
    for character_name, handle in id_handle:
      run_id = next(_run_counter)
      set_context(run_id, character_name, handle, btn_name)

      started = time.perf_counter()
      log_event("mainLoop", "RUN_START", handle=handle, func=btn_func.__name__,
                data=func_data)

      recording = None
      result = "UNKNOWN"
      history_message = ""

      try:
        stage = "window_validation"
        if not win32gui.IsWindow(handle):
          result = "INVALID_WINDOW"
          history_message = "윈도우 없음"
          print("핸들 없음", handle)
          sio.emit("logEvent", ["윈도우 없음", character_name, ERR_MSG])
          continue

        sio.emit("logEvent", [f"{btn_name} 시작", character_name, STATUS_MSG])

        # 윈도우 앞으로 가져오기
        stage = "window_activation"
        success, message = get_account.getWindow(handle)
        if not success:
          result = "WINDOW_ACTIVATION_FAILED"
          history_message = str(message)
          sio.emit("logEvent", [message, character_name, ERR_MSG])
          continue

        stage = "recording_start"
        recording = start_recording(character_name, run_id)

        # 절전 해제 및 상태 복구
        stage = "wake_recovery"
        if btn_name not in ("status_check_button", "임시"):
          restart_hunting = btn_func not in _NO_HUNTING_RECOVERY
          log_event("mainLoop", "WAKE_POLICY", restart_hunting=restart_hunting)
          success, message = waking_from_sleep.wake_and_recover(
            2, restart_hunting=restart_hunting
          )

          if not success:
            success, message = recover_schedule_failure(
              sio, message, character_name, handle, run_id
            )

          if not success:
            result = "WAKE_FAILED"
            history_message = str(message["message"] if isinstance(message, dict) else message)
            sio.emit("logEvent", [history_message, character_name, ERR_MSG])
            continue

        else:
          log_event("mainLoop", "WAKE_POLICY", "SKIPPED", reason="routine_handles_wake")

        # 버튼 루틴 실행
        stage = "data_validation"
        if len(func_data) != 5:
          result = "INVALID_DATA"
          history_message = "데이터 인덱스 에러"
          sio.emit("logEvent", ["데이터 인덱스 에러", character_name, ERR_MSG])
          continue

        func_data_copy = copy.deepcopy(func_data)

        if btn_name in _OMAN_ROOMS:
          if not rooms:
            raise RuntimeError("남은 목적지 없음")

          room = random.choice(rooms)
          rooms.remove(room)
          func_data_copy.append(room)
          log_event("mainLoop", "DESTINATION_SELECTED", goal=room)

        stage = "routine"
        success, data = btn_func(
          sio, func_data_copy, btn_name, character_name, handle
        )

        # 루틴 실패
        if not success:
          success, data = recover_schedule_failure(
            sio, data, character_name, handle, run_id
          )

        if not success:
          result = "ROUTINE_FAILED"
          history_message = str(data["message"])
          sio.emit("logEvent", [data["message"], character_name, ERR_MSG])
          continue

        # 절전 모드 및 성공 이후의 처리
        stage = "post_action"
        action = data["action"]
        message = data["message"]

        if action == "sleep":
          stage = "sleep_verify"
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
        log_event("mainLoop", "ERROR", "EXCEPTION", logging.ERROR, phase=stage,
                  error=str(e), error_type=type(e).__name__, exc_info=True)
        sio.emit("logEvent", [f"루틴 실행 오류: {e}", character_name, ERR_MSG])
        continue

      finally:
        try:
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
          except Exception as exc:
            log_event("mainLoop", "HISTORY_SEND", "FAILED", logging.ERROR,
                      error_type=type(exc).__name__, error=str(exc), exc_info=True)
          else:
            log_event("mainLoop", "HISTORY_SEND", "SENT")

          log_event("mainLoop", "RUN_END", result, phase=stage, message=history_message,
                    elapsed_ms=round((time.perf_counter()-started)*1000, 1))
        except Exception as exc:
          log_event("mainLoop", "RUN_END", "EXCEPTION", logging.ERROR, phase="cleanup",
                    routine_result=result, error_type=type(exc).__name__, error=str(exc),
                    elapsed_ms=round((time.perf_counter()-started)*1000, 1), exc_info=True)
          raise
        finally:
          clear_context()

  except Exception as exc:
    batch_result = "EXCEPTION"
    log_event("mainLoop", "BATCH_ERROR", "EXCEPTION", logging.ERROR,
              phase=stage, button_name=btn_name, error_type=type(exc).__name__,
              error=str(exc), exc_info=True)
    raise
  finally:
    sio.emit("task_finished", btn_name)
    log_event("mainLoop", "BATCH_END", batch_result, button_name=btn_name)
