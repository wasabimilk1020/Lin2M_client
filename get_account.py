import time
import win32gui
import win32com.client
shell = win32com.client.Dispatch("WScript.Shell")
from serial_comm import *
import img_search_utils
import re
import win32con
from log_context import log_event, trace_step

# 현재 실행중인 윈도우 핸들 목록 가져오기
def get_lin2m_hwnd_list():
  lin2m_handle_list=[]  #린2m 핸들 리스트

  def callback(_hwnd, _result: list):
    title = win32gui.GetWindowText(_hwnd)
    if win32gui.IsWindowEnabled(_hwnd) and win32gui.IsWindowVisible(_hwnd) and title is not None and len(title) > 0:
      _result.append(_hwnd)
    return True
  hwnd_list = []  #윈도우 핸들 리스트트
  win32gui.EnumWindows(callback, hwnd_list)
  
  for hwnd in hwnd_list:
    title = win32gui.GetWindowText(hwnd)
    result = title.split(' ')[0].strip()
    if result == "리니지2M":
      lin2m_handle_list.append(hwnd)
  return lin2m_handle_list

@trace_step
def get_account_list(sio):
  account_dict={} #{"아이디":handle value}
  lin_handles = get_lin2m_hwnd_list()

  for hwnd in lin_handles:
    raw_title = win32gui.GetWindowText(hwnd)
    
    # "리니지2M l " 제거
    clean_title = re.sub(r"^리니지2M\s*l\s*", "", raw_title).strip()

    if clean_title:  # 빈 문자열은 제외
        account_dict[clean_title] = hwnd
  # 가나다 순으로 정렬
  sorted_dict = dict(sorted(account_dict.items(), key=lambda x: x[0]))

  log_event("get_account_list", "DISCOVERED", count=len(sorted_dict), handles=list(sorted_dict.values()))
  return sorted_dict

@trace_step
def minimize_other_windows():
  game_handles = set(get_lin2m_hwnd_list())

  if not game_handles:
    log_event("minimize_other_windows", "DECISION", "SKIPPED", reason="no_game_windows")
    return

  hwnd_list = []

  def callback(hwnd, result):
    if hwnd in game_handles:
      return True

    if not win32gui.IsWindowVisible(hwnd):
      return True

    if win32gui.IsIconic(hwnd):
      return True

    title = win32gui.GetWindowText(hwnd)

    if not title or title in ("ngptop", "index.html?type=live"):
      return True

    if win32gui.GetClassName(hwnd) in (
      "Progman",
      "WorkerW",
      "Shell_TrayWnd",
      "Shell_SecondaryTrayWnd"
    ):
      return True
    
    result.append(hwnd)
    return True

  win32gui.EnumWindows(callback, hwnd_list)

  log_event("minimize_other_windows", "CANDIDATES", count=len(hwnd_list))
  for hwnd in hwnd_list:
    if win32gui.IsWindow(hwnd):
      print(hwnd, win32gui.GetWindowText(hwnd), win32gui.GetClassName(hwnd))
      win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)

@trace_step
def getWindow(handle):
  log_event("getWindow", "TARGET", handle=handle)

  try:
    # 최소화된 창이면 복원
    if win32gui.IsIconic(handle):
      win32gui.ShowWindow(handle, win32con.SW_RESTORE)
      time.sleep(0.3)

    flags = (
      win32con.SWP_NOSIZE |
      win32con.SWP_NOZORDER |
      win32con.SWP_NOACTIVATE
    )

    try:
      for attempt in range(3):
        win32gui.SetWindowPos(handle, None, 0, 180, 0, 0, flags)
        time.sleep(0.5)

        rect = win32gui.GetWindowRect(handle)
        log_event("getWindow", "POSITION_CHECK", "MATCH" if rect[:2] == (0, 180) else "NO_MATCH",
                  attempt=attempt+1, rect=rect, expected=(0, 180))
        if rect[:2] == (0, 180):
          break
      else:
        return False, "윈도우 이동 실패"

      # 클릭 위치에 대상 창이 있는지 확인
      x, y = 55, 240
      clicked_handle = win32gui.WindowFromPoint((x, y))

      if not clicked_handle or (
        clicked_handle != handle and
        not win32gui.IsChild(handle, clicked_handle)
      ):
        log_event("getWindow", "CLICK_TARGET", "MISMATCH", handle=handle,
                  clicked_handle=clicked_handle, point=(x, y))
        print("대상 창:", handle, win32gui.GetWindowRect(handle))
        print("클릭 좌표:", x, y)

        if clicked_handle:
          print("감지된 창:", clicked_handle)
          print("감지된 창 위치:", win32gui.GetWindowRect(clicked_handle))
          print("창 제목:", win32gui.GetWindowText(clicked_handle))
          print("창 클래스:", win32gui.GetClassName(clicked_handle))

        return False, "클릭 위치에 대상 창 없음"

      # 창 클릭
      success, message = randClick(x, y, 0, 0, 0.3)
      if not success:
        return False, message

    finally:
      # 기존 위치로 복원
      for attempt in range(3):
        win32gui.SetWindowPos(handle, None, 320, 180, 0, 0, flags)
        time.sleep(0.3)
        rect = win32gui.GetWindowRect(handle)
        log_event("getWindow", "RESTORE_CHECK", "MATCH" if rect[:2] == (320, 180) else "NO_MATCH",
                  attempt=attempt+1, rect=rect, expected=(320, 180))
        if rect[:2] == (320, 180):
          print("복원 성공:", handle, rect)
          break
         
        print("복원 실패:", handle, rect, "시도:", attempt + 1)
      else:
        raise RuntimeError(f"윈도우 위치 복원 실패: {handle}, {rect}")

    # 활성화 여부 확인
    foreground = win32gui.GetForegroundWindow()
    if foreground != handle:
      log_event("getWindow", "ACTIVATION_CHECK", "FAILED", handle=handle, foreground=foreground)
      return False, "윈도우 활성화 실패"

    log_event("getWindow", "ACTIVATION_CHECK", "SUCCESS", handle=handle, foreground=foreground)
    return True, "성공"

  except Exception as e:
    raise RuntimeError(f"윈도우 오류: {e}") from e