"""현재 작업자 스레드의 실행 ID와 공통 구조화 로그.

로그 기록만 추가하며 기존 함수의 반환값/예외 전파는 변경하지 않는다.
"""
import json
import logging
import math
import os
import threading
import time
import uuid
from datetime import datetime
from functools import wraps
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

_state = threading.local()
SESSION_ID = uuid.uuid4().hex
_client_id = None
_CONTEXT_FIELDS = ("run_id", "character_name", "handle", "routine")


def set_client_id(computer_id):
  global _client_id
  _client_id = computer_id


def set_context(run_id, character_name, handle, routine):
  _state.run_id = run_id
  _state.character_name = character_name
  _state.handle = handle
  _state.routine = routine


def clear_context():
  for name in (*_CONTEXT_FIELDS, "steps"):
    if hasattr(_state, name):
      delattr(_state, name)


def get_context():
  return {name: getattr(_state, name, None) for name in _CONTEXT_FIELDS}


def _event_context(fields):
  context = get_context()
  if "run_id" in fields and fields["run_id"] != context["run_id"]:
    # Delayed recording cleanup can run during the next character's routine.
    context = {name: fields.get(name) for name in _CONTEXT_FIELDS}
  return context


def _finite_json(value):
  if isinstance(value, float) and not math.isfinite(value):
    return None
  if isinstance(value, dict):
    return {key: _finite_json(item) for key, item in value.items()}
  if isinstance(value, (list, tuple)):
    return [_finite_json(item) for item in value]
  return value


class AgentLogFormatter(logging.Formatter):
  """클라이언트 로그를 한 줄당 하나의 JSON 객체로 기록한다."""
  def format(self, record):
    event = getattr(record, "agent_event", {})
    fields = event.get("fields", {})
    context = _event_context(fields)
    scope = list(getattr(_state, "steps", ())) if context == get_context() else []
    payload = {
      "schema_version": 1,
      "time": datetime.fromtimestamp(record.created).astimezone().isoformat(timespec="milliseconds"),
      "session_id": SESSION_ID,
      "computer_id": _client_id,
      "pid": os.getpid(),
      **context,
      "level": record.levelname,
      "step": event.get("step"),
      "event": event.get("event", "LOG"),
      "result": event.get("result"),
      "scope": scope,
      "source": f"{record.module}:{record.lineno}",
      "message": fields.get("message") if event else record.getMessage(),
      "details": fields,
    }
    if record.exc_info:
      payload["traceback"] = self.formatException(record.exc_info)
    try:
      return json.dumps(payload, ensure_ascii=False, default=str, allow_nan=False, separators=(",", ":"))
    except ValueError:
      return json.dumps(_finite_json(payload), ensure_ascii=False, default=str, allow_nan=False, separators=(",", ":"))


def configure_logging(log_dir):
  log_dir = Path(log_dir)
  log_dir.mkdir(parents=True, exist_ok=True)
  logger = logging.getLogger()
  logger.setLevel(logging.INFO)
  path = log_dir / "client.jsonl"
  if any(getattr(handler, "baseFilename", None) == str(path.resolve())
         for handler in logger.handlers):
    return
  handler = TimedRotatingFileHandler(path, when="midnight", interval=1,
                                    backupCount=7, encoding="utf-8")
  handler.setFormatter(AgentLogFormatter())
  logger.addHandler(handler)


def log_event(step, event, result=None, level=logging.INFO, *, exc_info=False, **fields):
  if not logging.getLogger().isEnabledFor(level):
    return
  logging.log(
    level, "%s %s %s", step, event, result,
    extra={"agent_event": {"step": step, "event": event, "result": result, "fields": fields}},
    exc_info=exc_info, stacklevel=2,
  )


def trace_step(func):
  """정상 반환·실패 반환·예외를 기록하고 원래 반환/예외는 그대로 전달한다."""
  @wraps(func)
  def wrapper(*args, **kwargs):
    previous_steps = getattr(_state, "steps", ())
    _state.steps = (*previous_steps, func.__name__)
    started = time.perf_counter()
    log_event(func.__name__, "START")
    try:
      try:
        value = func(*args, **kwargs)
      except Exception as e:
        log_event(func.__name__, "END", "EXCEPTION", logging.ERROR,
                  error=str(e), error_type=type(e).__name__, exc_info=True,
                  elapsed_ms=round((time.perf_counter()-started)*1000, 1))
        raise

      result = "COMPLETED"
      fields = {}
      if isinstance(value, bool):
        result = "SUCCESS" if value else "FAILED"
      elif isinstance(value, tuple) and value and isinstance(value[0], bool):
        result = "SUCCESS" if value[0] else "FAILED"
        if len(value) > 1:
          detail = value[1]
          if isinstance(detail, dict):
            if detail.get("action"):
              fields["action"] = detail["action"]
            if detail.get("message"):
              fields["message" if value[0] else "reason"] = detail["message"]
          elif isinstance(detail, str):
            fields["message" if value[0] else "reason"] = detail
      log_event(func.__name__, "END", result,
                elapsed_ms=round((time.perf_counter()-started)*1000, 1), **fields)
      return value
    finally:
      _state.steps = previous_steps

  return wrapper
