import logging
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RETENTION_SECONDS = 48 * 60 * 60

DEBUG_DIRS = (
  "waypoint_navigation/waypoint_click_debug",
  "yolo_navigation/r01_j01_debug",
  "yolo_navigation/j01_j02_debug",
  "yolo_navigation/j02_j03_debug",
)


def cleanup_debug_folders():
  # 최초 실행 시 기존 자료를 모두 삭제하고, 이후에는 48시간이 지난 자료만 삭제한다.
  marker = ROOT / ".navigation_debug_cleanup"
  try:
    marker.touch(exist_ok=False)
  except FileExistsError:
    pass
  except OSError:
    logging.exception("최초 디버그 정리 기록 생성 실패")

  cutoff = time.time() - RETENTION_SECONDS
  try:
    cutoff = max(cutoff, marker.stat().st_mtime)
  except OSError:
    logging.exception("최초 디버그 정리 기록 확인 실패")

  deleted = 0
  for relative_path in DEBUG_DIRS:
    debug_dir = ROOT / relative_path
    try:
      if any(p.is_symlink() or p.is_junction()
             for p in (debug_dir.parent, debug_dir)):
        logging.warning("디버그 정리 링크 경로 제외: %s", debug_dir)
        continue

      if not debug_dir.exists():
        continue

      for entry in debug_dir.iterdir():
        try:
          if entry.is_symlink() or entry.is_junction():
            continue

          if entry.stat().st_mtime > cutoff:
            continue

          if entry.is_dir():
            shutil.rmtree(entry)
          else:
            entry.unlink()
          deleted += 1
        except OSError:
          logging.exception("디버그 자료 삭제 실패: %s", entry)
    except OSError:
      logging.exception("디버그 폴더 정리 실패: %s", debug_dir)

  logging.info("event=DEBUG_CLEANUP deleted=%s", deleted)
