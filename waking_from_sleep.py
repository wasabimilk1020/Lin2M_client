import img_search_utils
import serial_comm
import time
from log_context import trace_step, log_event

@trace_step
def waking_from_sleep_and_deathChk(sleep_time):
  death_found, _ = img_search_utils.searchImg(
    'deathChk.png', beforeDelay=0, afterDelay=0, chkCnt=2, _region=(735, 590, 450, 200)
    )

  if death_found:
    success = True
  else:
    success, _ = img_search_utils.searchImg(
      'drag_chk.png', beforeDelay=0, afterDelay=0,
      chkCnt=2, justChk=True, _region=(822, 348, 274, 274)
    )

  if success:
    dragValues = {'fromStartX':900, 'toStartX':1015,
                  'fromStartY':590, 'toStartY':620,
                  'fromEndX':860, 'toEndX':1000,
                  'fromEndY':325, 'toEndY':345}
    serial_comm.mouseDrag(dragValues)
    time.sleep(sleep_time)

  # 페널티 클릭 루틴
  if death_found:
    img_search_utils.randClick(930, 770, 10, 10, 0) #여기 부활하기 같은 버튼 같은대 이미지 체크로 바꾸자.
    success, _ = img_search_utils.searchImg(
      'chk.png', beforeDelay=0, afterDelay=0, justChk=True, chkCnt=12,
      _region=(910, 180, 230, 70)
    )
    log_event("recovery_check", "END", "FOUND" if success else "NOT_FOUND", image="chk.png")
    if not success:
      return False, "페널티 체크 루틴 실패"
    return True, "사망체크 루틴 실행"

  return True, "절전해제 실행"
