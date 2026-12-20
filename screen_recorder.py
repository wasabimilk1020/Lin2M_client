import logging
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from threading import Lock


OUTPUT = Path(__file__).resolve().parent / "logs" / "screenshots"
CAPTURE = [
  "-f", "gdigrab", "-framerate", "15",
  "-offset_x", "320", "-offset_y", "180",
  "-video_size", "1280x720", "-i", "desktop"
]
STOP_TIMEOUT = 15
KILL_TIMEOUT = 5

_recording_lock = Lock()
_active_paths = set()
_unfinished_processes = {}


def _reap_unfinished():
  # 호출자는 _recording_lock을 보유해야 한다.
  for path, process in list(_unfinished_processes.items()):
    if process.poll() is not None:
      del _unfinished_processes[path]
      logging.info("step=recording event=PROCESS_EXIT pid=%s path=%s", process.pid, path)


def start_recording(character_name, run_id):
  try:
    import imageio_ffmpeg

    with _recording_lock:
      _reap_unfinished()
      if _active_paths or _unfinished_processes:
        logging.warning("run=%s 이전 녹화가 아직 종료되지 않아 녹화 생략", run_id)
        return None

      folder = OUTPUT / "recording"
      folder.mkdir(parents=True, exist_ok=True)
      name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(character_name))
      stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
      path = folder / f"{stamp}_run{run_id}_{name}.mp4"
      command = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error",
        "-nostats", "-stdin", "-n", *CAPTURE, "-an", "-c:v", "libx264",
        "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-r", "15",
        "-b:v", "2M", "-maxrate", "2M", "-bufsize", "4M",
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
      _active_paths.add(path)

    logging.info("run=%s step=recording event=START pid=%s", run_id, process.pid)
    return process, path, errors
  except Exception:
    logging.exception("run=%s 녹화 시작 실패", run_id)
    return None


def stop_recording(recording, run_id, result):
  if recording is None:
    return

  process, path, errors = recording
  forced = False
  try:
    with errors:
      try:
        process.communicate(input=b"q\n", timeout=STOP_TIMEOUT)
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
        if not path.exists() or path.stat().st_size < 1024:
          path.unlink(missing_ok=True)
          logging.error("run=%s 녹화 파일 없음 또는 크기 부족", run_id)
        elif result in ("SUCCESS", "SKIPPED"):
          path.unlink()
          logging.info("run=%s step=recording event=END result=DELETED", run_id)
        else:
          saved = path.rename(OUTPUT / path.name)
          logging.info("run=%s step=recording event=END result=%s path=%s",
                       run_id, "PARTIAL_SAVED" if incomplete else "SAVED", saved)
  except Exception:
    logging.exception("run=%s 녹화 종료 또는 파일 처리 실패 path=%s", run_id, path)
  finally:
    with _recording_lock:
      if process.poll() is None:
        _unfinished_processes[path] = process
      _active_paths.discard(path)


def delete_screenshot_files():
  with _recording_lock:
    _reap_unfinished()
    protected = _active_paths | set(_unfinished_processes)
    for folder in (OUTPUT, OUTPUT / "recording"):
      if not folder.is_dir():
        continue
      for path in folder.iterdir():
        if not path.is_file() or path in protected:
          continue
        if folder != OUTPUT and path.suffix.lower() != ".mp4":
          continue
        try:
          path.unlink(missing_ok=True)
        except OSError:
          # 다른 프로세스에서 사용 중인 파일 등은 보존하고 나머지는 삭제한다.
          logging.warning("녹화 파일 삭제 실패 path=%s", path, exc_info=True)
