import img_search_utils
import serial_comm
import time
from log_context import trace_step, log_event
import check_hunting

@trace_step
def wake_and_recover(sleep_time, hunting_found=None, restart_hunting=True):
  log_event("wake_and_recover", "POLICY", restart_hunting=restart_hunting, hunting_found=hunting_found)
  death_found = False
  wake_required = True

  # 사냥 상태 확인
  if hunting_found is None:
    hunting_found, _ = check_hunting.checkHunting()

  log_event("wake_and_recover", "HUNTING_STATE", "ACTIVE" if hunting_found is True else "NOT_ACTIVE")
  if hunting_found is not True:
    # 사망 상태 확인
    death_found, _ = img_search_utils.img_matchTemplate(
      ["deathChk.png"],
      762, 560, 398, 238,
      chk_cnt=2, gray=True
    )

    log_event("wake_and_recover", "DEATH_STATE", "FOUND" if death_found else "NOT_FOUND")
    # 사망 미검출 시 절전 상태 확인
    if not death_found:
      success, _ = img_search_utils.searchImg(
        'drag_chk.png', beforeDelay=0, afterDelay=0,
        chkCnt=2, justChk=True, _region=(822, 348, 274, 274)
      )

      if not success:
        success, death_penalty_found = recover_death_penalty()

        if not death_penalty_found:
          return True, "절전 모드 미검출"

        if not success:
          return False, "페널티 체크 루틴 실패"

        death_found = True
        wake_required = False

  log_event("wake_and_recover", "WAKE_DECISION", "REQUIRED" if wake_required else "SKIPPED", death_found=death_found)
  if wake_required:

    # 절전 모드 해제
    dragValues = {'fromStartX':900, 'toStartX':1015,
                  'fromStartY':590, 'toStartY':620,
                  'fromEndX':860, 'toEndX':1000,
                  'fromEndY':325, 'toEndY':345}

    serial_comm.mouseDrag(dragValues)
    time.sleep(sleep_time)

    # 사망 처리 루틴
    if death_found:
      success, _ = recover_death_penalty()

      if not success:
        return False, "페널티 체크 루틴 실패"

  # 사망 복구 및 휴식 상태 공통 처리 루틴
  log_event("wake_and_recover", "RECOVERY_DECISION",
            "REQUIRED" if restart_hunting and (death_found or hunting_found is False) else "SKIPPED",
            death_found=death_found, hunting_found=hunting_found, restart_hunting=restart_hunting)
  if restart_hunting and (death_found or hunting_found is False):
    success, _ = img_search_utils.searchImg(
      'portion.png', beforeDelay=0, afterDelay=7,
      _region=(355, 255, 200, 220)
    )

    # 잡화 클릭 실패 시 미검출된 사망 상태 확인
    if not success and not death_found:
      success, death_penalty_found = recover_death_penalty()

      if death_penalty_found:
        if not success:
          return False, "페널티 체크 루틴 실패"

        death_found = True

        success, _ = img_search_utils.searchImg(
          'portion.png', beforeDelay=0, afterDelay=7,
          _region=(355, 255, 200, 220)
        )

    if not success:
      return False, "잡화 클릭 실패"

    success, _ = img_search_utils.searchImg(
      'auto_get.png', beforeDelay=0, afterDelay=0.5,
      _region=(1182, 720, 295, 228), chkCnt=20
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
      'schedule_reset.png', beforeDelay=0, afterDelay=0.5,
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
    time.sleep(3)

    if not success:
      return False, {"message": "스케쥴 시작 실패", "retry": True}

    if death_found:
      return True, "사망 복구 및 스케쥴 재시작 완료"

    return True, "스케쥴 재시작 완료"

  return True, "절전해제 완료"

@trace_step
def recover_death_penalty():
  death_penalty_found, _ = img_search_utils.searchImg(
    'death_penalty_chk.png', beforeDelay=0, afterDelay=1,
    _region=(779, 663, 367, 227)
  )

  if not death_penalty_found:
    death_penalty_found, _ = img_search_utils.searchImg(
      'recover_on_village.png', beforeDelay=0, afterDelay=5,
      _region=(789, 659, 342, 233)
    )

  if not death_penalty_found:
    log_event("recover_death_penalty", "STATE", "NOT_FOUND")
    return False, False

  success, _ = img_search_utils.searchImg(
    'chk.png', beforeDelay=0, afterDelay=0,
    justChk=True,
    _region=(498, 710, 223, 226)
  )

  log_event("recovery_check", "END",
            "FOUND" if success else "NOT_FOUND", image="chk.png")

  log_event("recover_death_penalty", "STATE", "RECOVERED" if success else "FAILED",
            death_penalty_found=death_penalty_found)
  return success, death_penalty_found