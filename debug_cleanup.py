import logging
import re
from datetime import datetime
import shutil
import time
from pathlib import Path
from log_context import log_event

ROOT = Path(__file__).resolve().parent
RETENTION_SECONDS = 48 * 60 * 60

DEBUG_DIRS = (
  "waypoint_navigation/waypoint_click_debug",
  "yolo_navigation/r01_j01_debug",
  "yolo_navigation/j01_j02_debug",
  "yolo_navigation/j02_j03_debug",
)


def new_debug_run():
  from waypoint_navigation import dungeon_paths
  folder = ROOT / 'debug' / dungeon_paths.DUNGEON_DIR.name / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
  folder.mkdir(parents=True)
  return folder


def expired_runs(cutoff):
  root = ROOT / 'debug'
  if not root.is_dir() or root.is_symlink() or root.is_junction():
    return
  for dungeon in root.iterdir():
    if dungeon.is_symlink() or dungeon.is_junction() or not dungeon.is_dir():
      continue
    for run in dungeon.iterdir():
      if not re.fullmatch(r'[0-9]{8}_[0-9]{6}_[0-9]{6}', run.name):
        continue
      if run.is_symlink() or run.is_junction() or not run.is_dir():
        continue
      log = run / 'result.jsonl'
      if run.stat().st_mtime <= cutoff and (not log.exists() or log.stat().st_mtime <= cutoff):
        yield run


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

  try:
    for run in expired_runs(time.time() - RETENTION_SECONDS):
      try:
        shutil.rmtree(run)
        deleted += 1
      except OSError:
        logging.exception("디버그 실행 폴더 삭제 실패: %s", run)
  except OSError:
    logging.exception("던전 디버그 폴더 확인 실패")

  log_event("debug_cleanup", "END", deleted=deleted)
