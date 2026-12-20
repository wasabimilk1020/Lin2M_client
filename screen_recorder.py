import logging
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path


OUTPUT = Path(__file__).resolve().parent / "logs" / "screenshots"
CAPTURE = [
  "-f", "gdigrab", "-framerate", "15",
  "-offset_x", "320", "-offset_y", "180",
  "-video_size", "1280x720", "-i", "desktop"
]


def start_recording(character_name, run_id):
  try:
    import imageio_ffmpeg

    # 로그삭제 버튼은 screenshots 바로 아래의 파일만 삭제한다.
    folder = OUTPUT / "recording"
    folder.mkdir(parents=True, exist_ok=True)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(character_name))
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = folder / f"{stamp}_run{run_id}_{name}.mp4"
    command = [
      imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error",
      "-nostats", "-n", *CAPTURE, "-an", "-c:v", "libx264",
      "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-r", "15",
      "-b:v", "2M", "-maxrate", "2M", "-bufsize", "4M", str(path)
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
    logging.info("run=%s step=recording event=START pid=%s", run_id, process.pid)
    return process, path, errors
  except Exception:
    logging.exception("run=%s 녹화 시작 실패", run_id)
    return None


def stop_recording(recording, run_id, result):
  if recording is None:
    return

  process, path, errors = recording
  try:
    with errors:
      try:
        process.communicate(input=b"q\n", timeout=5)
      except Exception:
        process.kill()
        process.wait(timeout=2)
        raise
      if process.returncode or not path.exists() or path.stat().st_size < 1024:
        errors.seek(0)
        detail = errors.read(2048).decode("utf-8", errors="replace")
        logging.error("run=%s 녹화 실패 code=%s %s", run_id, process.returncode, detail)
        if path.exists() and path.stat().st_size < 1024:
          path.unlink()
        return

    if result in ("SUCCESS", "SKIPPED"):
      path.unlink()
      logging.info("run=%s step=recording event=END result=DELETED", run_id)
    else:
      saved = path.rename(OUTPUT / path.name)
      logging.info("run=%s step=recording event=END result=SAVED path=%s", run_id, saved)
  except Exception:
    logging.exception("run=%s 녹화 종료 또는 파일 처리 실패 path=%s", run_id, path)
