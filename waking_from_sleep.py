import img_search_utils
import serial_comm
import time
from log_context import trace_step, log_event

@trace_step
def waking_from_sleep_and_deathChk(btn_name, sleep_time):
  # 기존 버튼별 사망 체크 예외 유지
  if btn_name not in ("파티초대", "자동사냥"):
    death_found, _ = img_search_utils.searchImg(
      'deathChk.png', beforeDelay=0, afterDelay=0, chkCnt=2,
      _region=(735, 590, 450, 200)
    )
    log_event("death_check", "END", "FOUND" if death_found else "NOT_FOUND", image="deathChk.png")
  else:
    death_found = False
    log_event("death_check", "END", "SKIPPED", button=btn_name)

  # 절전모드 해제 (기존 드래그 좌표 유지)
  dragValues = {'fromStartX':900, 'toStartX':1015, 'fromStartY':590, 'toStartY':620,
                'fromEndX':860, 'toEndX':1000, 'fromEndY':325, 'toEndY':345}
  serial_comm.mouseDrag(dragValues)
  time.sleep(sleep_time)

  # 페널티 클릭 루틴
  if death_found:
    img_search_utils.randClick(930, 770, 10, 10, 0)
    success, _ = img_search_utils.searchImg(
      'chk.png', beforeDelay=0, afterDelay=0, justChk=True, chkCnt=12,
      _region=(910, 180, 230, 70)
    )
    log_event("recovery_check", "END", "FOUND" if success else "NOT_FOUND", image="chk.png")
    if not success:
      return False, "페널티 체크 루틴 실패"
    return True, "사망체크 루틴 실행"

  return True, "절전해제 실행"
