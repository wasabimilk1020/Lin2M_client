import img_search_utils
import serial_comm
import time
from log_context import trace_step, log_event
import check_hunting


# @trace_step
# def waking_from_sleep_and_deathChk(sleep_time):
#   death_found, _ = img_search_utils.searchImg(
#     'deathChk.png', beforeDelay=0, afterDelay=0, 
#     chkCnt=2, justChk=True,
#     _region=(735, 590, 450, 200)
#   )

#   if death_found:
#     success = True
#   else:
#     success, _ = img_search_utils.searchImg(
#       'drag_chk.png', beforeDelay=0, afterDelay=0,
#       chkCnt=2, justChk=True, _region=(822, 348, 274, 274)
#     )

#   if success:
#     dragValues = {'fromStartX':900, 'toStartX':1015,
#                   'fromStartY':590, 'toStartY':620,
#                   'fromEndX':860, 'toEndX':1000,
#                   'fromEndY':325, 'toEndY':345}
#     serial_comm.mouseDrag(dragValues)
#     time.sleep(sleep_time)

#   # 페널티 클릭 루틴
#   if death_found:
#     img_search_utils.randClick(930, 770, 10, 10, 0) #여기 부활하기 같은 버튼 같은대 이미지 체크로 바꾸자.
#     success, _ = img_search_utils.searchImg(
#       'chk.png', beforeDelay=0, afterDelay=0, justChk=True, chkCnt=12,
#       _region=(910, 180, 230, 70)
#     )
#     log_event("recovery_check", "END", "FOUND" if success else "NOT_FOUND", image="chk.png")
#     if not success:
#       return False, "페널티 체크 루틴 실패"
#     return True, "사망체크 루틴 실행"

#   return True, "절전해제 실행"

@trace_step
def wake_and_recover(sleep_time, hunting_found=None, restart_hunting=True):
  death_found = False

  # 사냥 상태 확인
  if hunting_found is None:
    hunting_found, _ = check_hunting.checkHunting()

  # 사냥 상태 미검출 또는 사냥 검사 생략 시
  if hunting_found is not True:

    # 사망 상태 확인
    death_found, _ = img_search_utils.img_matchTemplate(
      ["deathChk.png"],
      762, 560, 398, 238,
      chk_cnt=2, gray=True
    )

    # 사망 상태가 아니라면 절전 상태 확인
    if not death_found:
      success, _ = img_search_utils.searchImg(
        'drag_chk.png', beforeDelay=0, afterDelay=0,
        chkCnt=2, justChk=True, _region=(822, 348, 274, 274)
      )

      if not success:
        return True, "절전 모드 미검출"

  # 절전 모드 해제
  dragValues = {'fromStartX':900, 'toStartX':1015,
                'fromStartY':590, 'toStartY':620,
                'fromEndX':860, 'toEndX':1000,
                'fromEndY':325, 'toEndY':345}

  serial_comm.mouseDrag(dragValues)
  time.sleep(sleep_time)

  # 사망 처리 루틴
  if death_found:
    success, _ = img_search_utils.searchImg(
      'death_penalty_chk.png', beforeDelay=0, afterDelay=1,
      _region=(779, 663, 367, 227)
    )

    if not success:
      success, _ = img_search_utils.searchImg(
        'recover_on_village.png', beforeDelay=0, afterDelay=5,
        _region=(789, 659, 342, 233)
      )

    success, _ = img_search_utils.searchImg(
      'chk.png', beforeDelay=0, afterDelay=0,
      justChk=True,
      _region=(910, 180, 230, 70)
    )

    log_event("recovery_check", "END",
              "FOUND" if success else "NOT_FOUND", image="chk.png")

    if not success:
      return False, "페널티 체크 루틴 실패"

  # 사망 복구 및 휴식 상태 공통 처리 루틴
  if restart_hunting and (death_found or hunting_found is False):

    success, _ = img_search_utils.searchImg(
      'portion.png', beforeDelay=0, afterDelay=5,
      _region=(355, 255, 200, 220)
    )

    if not success:
      return False, "잡화 클릭 실패"

    success, _ = img_search_utils.searchImg(
      'auto_get.png', beforeDelay=0, afterDelay=0.5,
      _region=(1182, 720, 295, 228), chkCnt=15
    )

    if not success:
      return False, "자동 담기 실패"

    serial_comm.randClick(1450, 825, 10, 10, 0.5)

    img_search_utils.searchImg(
      'confirm.png', beforeDelay=0, afterDelay=1,
      chkCnt=2, _region=(920, 580, 300, 200)
    )

    serial_comm.escKey()
    time.sleep(1)

    # 스케쥴 설정
    serial_comm.keyboard('v')

    img_search_utils.searchImg(
      'stop_schedule.png', beforeDelay=0.5, afterDelay=0,
      chkCnt=2, _region=(1260, 790, 300, 100)
    )

    img_search_utils.searchImg(
      'schedule_reset.png', beforeDelay=0, afterDelay=0,
      chkCnt=2, _region=(983, 725, 256, 221)
    )

    success, _ = img_search_utils.searchImg(
      'memory_place.png', beforeDelay=0, afterDelay=1,
      _region=(320, 400, 200, 150)
    )

    if not success:
      return False, "기억장소 메뉴 실패"

    # 장소 클릭
    serial_comm.randClick(660, 345, 10, 10, 1)

    # 시간충전 좌표
    success, result_coord = img_search_utils.searchImg(
      'plus.png', beforeDelay=0, afterDelay=0,
      justChk=True, _region=(1450, 340, 200, 100)
    )

    if not success:
      return False, "시간충전 좌표 못찾음"

    for i in range(7):
      serial_comm.randClick(
        result_coord[0], result_coord[1], 0, 0, 0.3
      )

    # 스케쥴 시작
    success, _ = img_search_utils.check_brightness(
      (1370, 825, 91, 22), threshold=110
    )
    time.sleep(3) #안정화를 위한
    if not success:
      return False, "스케쥴 시작 실패"

    if death_found:
      return True, "사망 복구 및 스케쥴 재시작 완료"

    return True, "스케쥴 재시작 완료"

  return True, "절전해제 완료"