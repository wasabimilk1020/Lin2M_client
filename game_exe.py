import win32gui
import win32com.client
import img_search_utils
import time
import serial_comm
from log_context import trace_step, log_event

shell = win32com.client.Dispatch("WScript.Shell")


@trace_step
def getWindow(handle):
  try:
    if not win32gui.IsWindow(handle):
      return False, "유효하지 않은 윈도우 핸들"

    time.sleep(0.1)
    shell.SendKeys('%')
    win32gui.SetForegroundWindow(handle)
    time.sleep(0.1)

    if win32gui.GetForegroundWindow() != handle:
      return False, "윈도우 활성화 실패"
    
    serial_comm.startClick(0, 0, 0, 0, 0)
    return True, "성공"

  except Exception as e:
    raise RuntimeError(f"윈도우 오류: {e}") from e


@trace_step
def start_game():
  handle = win32gui.FindWindow(None, "PURPLE")
  log_event("start_game", "LAUNCHER_WINDOW", handle=handle)

  success, message = getWindow(handle)
  if not success:
    return False, message

  success, _ = img_search_utils.searchImg(
    'lineage_symbol.png',
    beforeDelay=0,
    afterDelay=4,
    _region=(0, 84, 218, 225)
  )
  if not success:
    return False, "리니지 심볼 인식 실패"

  success, _ = img_search_utils.searchImg(
    'game_start_1.png',
    beforeDelay=0,
    afterDelay=1,
    _region=(0, 0, 1920, 1080)
  )
  if not success:
    return False, "게임 시작 버튼 인식 실패"

  success, _ = img_search_utils.searchImg(
    'purple_list_btn.png',
    beforeDelay=0,
    afterDelay=0,
    _region=(0, 0, 1920, 1080)
  )
  if not success:
    return False, "퍼플 리스트 버튼 인식 실패"

  for i in range(7):
    success, _ = img_search_utils.searchImg(
      'game_start_2.png',
      beforeDelay=5,
      afterDelay=0,
      _region=(0, 0, 1920, 1080)
    )
    if success:
      return True, "게임 시작 버튼 인식 성공"

  return False, "게임 시작 버튼 탐색 시간 초과"


if __name__ == "__main__":
  success, message = start_game()
  print(message)