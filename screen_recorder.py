import logging
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from threading import Lock, Timer
from log_context import log_event


OUTPUT = Path(__file__).resolve().parent / "logs" / "recordings"
SCREENSHOTS = OUTPUT.parent / "screenshots"
CAPTURE = [
  "-f", "gdigrab", "-framerate", "15",
  "-offset_x", "320", "-offset_y", "180",
  "-video_size", "1280x720", "-i", "desktop"
]
MAX_RECORDING_SECONDS = 5 * 60
MAX_RECORDING_BYTES = 100 * 1024 * 1024
STOP_TIMEOUT = 15
KILL_TIMEOUT = 5
WATCHDOG_GRACE = 5
REMUX_TIMEOUT = 30

_recording_lock = Lock()
_active_paths = set()
_unfinished_processes = {}


def _watchdog(process, run_id, path):
  # FFmpeg의 자체 시간 제한과 별도로, 비정상적으로 살아 있는 녹화도 종료 시도한다.
  try:
    if process.poll() is None:
      log_event("recording", "WATCHDOG", "TIME_LIMIT", logging.WARNING,
                run_id=run_id, pid=process.pid, path=str(path))
      process.kill()
      process.wait(timeout=KILL_TIMEOUT)
  except Exception as exc:
    log_event("recording", "WATCHDOG", "FAILED", logging.ERROR, run_id=run_id,
              pid=process.pid, error_type=type(exc).__name__, error=str(exc), exc_info=True)


def _finish_file(path, run_id, result, ffmpeg_exe, incomplete):
  # 호출자는 _recording_lock을 보유해야 하며 녹화 프로세스가 종료된 후 호출한다.
  if not path.exists() or path.stat().st_size < 1024:
    path.unlink(missing_ok=True)
    log_event("recording", "END", "FILE_MISSING_OR_EMPTY", logging.ERROR, run_id=run_id, path=str(path))
    return

  if result in ("SUCCESS", "SKIPPED"):
    path.unlink()
    log_event("recording", "END", "DELETED", run_id=run_id, path=str(path), routine_result=result)
    return

  # 녹화 중에는 강제 종료에도 일부 영상이 남는 fragmented MP4를 사용한다.
  # 오류 영상 저장 시 재인코딩 없이 일반 MP4로 변환하여 탐색 호환성을 높인다.
  temporary = path.with_name(path.stem + ".finalizing.mp4")
  saved = OUTPUT / path.name
  remuxed = False
  try:
    command = [
      ffmpeg_exe, "-hide_banner", "-loglevel", "error", "-nostdin", "-n",
      "-i", str(path), "-map", "0:v:0", "-c", "copy",
      "-movflags", "+faststart", str(temporary)
    ]
    with tempfile.TemporaryFile() as remux_errors:
      completed = subprocess.run(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=remux_errors, creationflags=subprocess.CREATE_NO_WINDOW,
        timeout=REMUX_TIMEOUT
      )
      if completed.returncode != 0:
        remux_errors.seek(0)
        detail = remux_errors.read(2048).decode("utf-8", errors="replace")
        raise RuntimeError(f"MP4 변환 실패 code={completed.returncode} {detail}")

    if not temporary.exists() or temporary.stat().st_size < 1024:
      raise RuntimeError("MP4 변환 파일 없음 또는 크기 부족")

    temporary.rename(saved)
    remuxed = True
  except Exception:
    logging.exception("run=%s MP4 변환 실패, 원본 영상 보존 path=%s", run_id, path)
  finally:
    try:
      temporary.unlink(missing_ok=True)
    except OSError:
      logging.warning("run=%s 임시 MP4 삭제 실패 path=%s", run_id, temporary,
                      exc_info=True)

  if remuxed:
    try:
      path.unlink()
    except OSError:
      logging.warning("run=%s 원본 임시 녹화 삭제 실패 path=%s", run_id, path,
                      exc_info=True)
  else:
    path.rename(saved)

  log_event("recording", "END", "PARTIAL_SAVED" if incomplete else "SAVED",
            run_id=run_id, remuxed=remuxed, path=str(saved), routine_result=result)


def _reap_unfinished():
  # 호출자는 _recording_lock을 보유해야 한다.
  for path, (process, run_id, result, ffmpeg_exe) in list(_unfinished_processes.items()):
    if process.poll() is not None:
      log_event("recording", "PROCESS_EXIT", run_id=run_id, pid=process.pid, path=str(path))
      try:
        _finish_file(path, run_id, result, ffmpeg_exe, incomplete=True)
      except Exception as exc:
        log_event("recording", "PROCESS_EXIT", "FILE_FINALIZE_FAILED", logging.ERROR,
                  run_id=run_id, path=str(path), error_type=type(exc).__name__,
                  error=str(exc), exc_info=True)
        continue
      del _unfinished_processes[path]


def start_recording(character_name, run_id):
  try:
    import imageio_ffmpeg

    with _recording_lock:
      _reap_unfinished()
      if _active_paths or any(p.poll() is None for p, *_ in _unfinished_processes.values()):
        log_event("recording", "START", "SKIPPED", logging.WARNING, run_id=run_id,
                  reason="previous_recording_active")
        return None

      folder = OUTPUT / "recording"
      folder.mkdir(parents=True, exist_ok=True)
      name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(character_name))
      stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
      path = folder / f"{stamp}_run{run_id}_{name}.mp4"
      ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
      command = [
        ffmpeg_exe, "-hide_banner", "-loglevel", "error",
        "-nostats", "-stdin", "-n", *CAPTURE, "-an", "-c:v", "libx264",
        "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-r", "15",
        "-b:v", "2M", "-maxrate", "2M", "-bufsize", "4M",
        "-t", str(MAX_RECORDING_SECONDS), "-fs", str(MAX_RECORDING_BYTES),
        "-g", "15", "-movflags", "+frag_keyframe+empty_moov+default_base_moof",
        "-flush_packets", "1", str(path)
      ]
      errors = tempfile.TemporaryFile()
      try:
        process = subprocess.Popen(
          command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
          stderr=errors, creationflags=subprocess.CREATE_NO_WINDOW
        )
      except Exception:
        errors.close()
        raise
      watchdog = Timer(MAX_RECORDING_SECONDS + WATCHDOG_GRACE, _watchdog,
                       args=(process, run_id, path))
      watchdog.daemon = True
      try:
        watchdog.start()
      except Exception:
        logging.exception("run=%s 녹화 감시 타이머 시작 실패 pid=%s", run_id, process.pid)
      _active_paths.add(path)

    log_event("recording", "START", "PROCESS_STARTED", run_id=run_id, pid=process.pid,
              path=str(path), limit_seconds=MAX_RECORDING_SECONDS, limit_bytes=MAX_RECORDING_BYTES)
    return process, path, errors, ffmpeg_exe, watchdog
  except Exception as exc:
    log_event("recording", "START", "FAILED", logging.ERROR, run_id=run_id,
              error_type=type(exc).__name__, error=str(exc), exc_info=True)
    return None


def stop_recording(recording, run_id, result):
  if recording is None:
    log_event("recording", "END", "SKIPPED", run_id=run_id, reason="no_recording")
    return

  process, path, errors, ffmpeg_exe, watchdog = recording
  forced = False
  file_finished = False
  try:
    with errors:
      try:
        if process.poll() is None:
          process.communicate(input=b"q\n", timeout=STOP_TIMEOUT)
        else:
          process.communicate()
      except Exception:
        logging.exception("run=%s 녹화 정상 종료 실패 pid=%s", run_id, process.pid)
        if process.poll() is None:
          forced = True
          try:
            process.kill()
            process.wait(timeout=KILL_TIMEOUT)
          except Exception:
            logging.exception("run=%s 녹화 강제 종료 실패 pid=%s", run_id, process.pid)

      if process.poll() is None:
        logging.error("run=%s 녹화 프로세스 종료 미확인 pid=%s path=%s", run_id, process.pid, path)
        return

      incomplete = forced or process.returncode != 0
      if incomplete:
        errors.seek(0)
        detail = errors.read(2048).decode("utf-8", errors="replace")
        logging.error("run=%s 녹화 비정상 종료 code=%s %s", run_id, process.returncode, detail)

      with _recording_lock:
        _finish_file(path, run_id, result, ffmpeg_exe, incomplete)
        file_finished = True
  except Exception:
    logging.exception("run=%s 녹화 종료 또는 파일 처리 실패 path=%s", run_id, path)
  finally:
    with _recording_lock:
      if not file_finished:
        _unfinished_processes[path] = (process, run_id, result, ffmpeg_exe)
      if process.poll() is not None:
        watchdog.cancel()
      _active_paths.discard(path)


def delete_screenshot_files():
  deleted = 0
  failed = 0
  with _recording_lock:
    _reap_unfinished()
    protected = _active_paths | set(_unfinished_processes)
    for folder in (SCREENSHOTS, OUTPUT, OUTPUT / "recording", SCREENSHOTS / "recording"):
      if not folder.is_dir():
        continue
      for path in folder.iterdir():
        if not path.is_file() or path in protected:
          continue
        if folder.name == "recording" and path.suffix.lower() != ".mp4":
          continue
        try:
          path.unlink(missing_ok=True)
          deleted += 1
        except OSError:
          failed += 1
          # 다른 프로세스에서 사용 중인 파일 등은 보존하고 나머지는 삭제한다.
          logging.warning("녹화 파일 삭제 실패 path=%s", path, exc_info=True)
  log_event("recording_cleanup", "END", "PARTIAL" if failed else "COMPLETED",
            deleted=deleted, failed=failed)
