import serial_comm
import check_hunting
import img_search_utils
from log_context import trace_step, log_event
import time

ERR_MSG = 0
STATUS_MSG = 1
RECOVERY_MSG = 2

@trace_step
def go_to_sleep_and_huntingChk(btn_name, character_name, sio):
  for i in range(4):
    serial_comm.keyboard('g')
    sleep_found, _ = img_search_utils.searchImg(
      'sleepChk.png', beforeDelay=0.5, afterDelay=0,
      chkCnt=2, _region=(850, 455, 200, 200)
    )

    if sleep_found:
      break

    for j in range(30):
      hp_found, _ = img_search_utils.check_hsv_pixels(
        355, 192, 40, 15,
        ranges=[((4, 200, 130), (10, 255, 200))]
      )

      if hp_found:
        break

      time.sleep(0.5)

    log_event(
      "sleep_verify", "HP_CHECK",
      "FOUND" if hp_found else "NOT_FOUND",
      checks=j + 1
    )

    if not hp_found:
      break

    sleep_found, _ = img_search_utils.searchImg(
      'sleepChk.png', beforeDelay=0.5, afterDelay=0,
      _region=(850, 455, 200, 200)
    )

    log_event(
      "sleep_verify", "RETRY",
      "FOUND" if sleep_found else "NOT_FOUND"
    )

    if sleep_found:
      break

  log_event(
    "sleep_verify", "END",
    "FOUND" if sleep_found else "NOT_FOUND",
    checks=i + 1
  )

  success, hunting_status = check_hunting.checkHunting()

  log_event(
    "hunting_verify", "END",
    "FOUND" if success else "NOT_FOUND",
    status=hunting_status
  )

  if not success:
    sio.emit("logEvent", [hunting_status, character_name, ERR_MSG])
    return False, hunting_status

  message = f"{btn_name}, {hunting_status} 완료"

  flag = RECOVERY_MSG if btn_name in ("사냥", "초기화", "status_check_button") and sleep_found else STATUS_MSG

  sio.emit("logEvent", [message, character_name, flag])
  return True, message
