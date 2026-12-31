import json
import logging
import threading
import time
from datetime import date, timedelta
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from log_context import (configure_logging, log_event, set_context, clear_context,
                         trace_step, SESSION_ID)
from test_morning_routines import load_functions


class AgentLoggingTest(unittest.TestCase):
  def setUp(self):
    self.temp = TemporaryDirectory()
    self.addCleanup(self.temp.cleanup)
    self.folder = Path(self.temp.name)
    self.root = logging.getLogger()
    self.handlers = list(self.root.handlers)
    self.level = self.root.level
    self.root.handlers = []
    self.addCleanup(self.restore_logger)
    clear_context()
    self.addCleanup(clear_context)
    configure_logging(self.folder)

  def restore_logger(self):
    for handler in self.root.handlers:
      handler.close()
    self.root.handlers = self.handlers
    self.root.setLevel(self.level)

  def records(self):
    return [json.loads(line) for line in (self.folder / "client.jsonl").read_text(encoding="utf-8").splitlines()]

  def test_single_jsonl_handler_and_structured_context(self):
    configure_logging(self.folder)
    self.assertEqual(len(self.root.handlers), 1)
    set_context(3, "캐릭터A", 123, "오만1층")
    log_event("searchImg", "END", "NOT_FOUND", image="chk.png", region=(1, 2, 3, 4))
    record, = self.records()
    self.assertEqual((record["session_id"], record["run_id"]), (SESSION_ID, 3))
    self.assertEqual(record["character_name"], "캐릭터A")
    self.assertEqual(record["handle"], 123)
    self.assertEqual(record["routine"], "오만1층")
    self.assertEqual(record["details"]["region"], [1, 2, 3, 4])
    self.assertEqual(record["result"], "NOT_FOUND")
    self.assertEqual(record["step"], "searchImg")
    self.assertEqual(record["event"], "END")
    self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["client.jsonl"])

  def test_legacy_logs_are_not_changed(self):
    for filename in ("client.log", "agent.jsonl"):
      (self.folder / filename).write_text("old content", encoding="utf-8")
    configure_logging(self.folder)
    logging.info("new message")
    self.assertEqual(self.records()[0]["message"], "new message")
    for filename in ("client.log", "agent.jsonl"):
      self.assertEqual((self.folder / filename).read_text(encoding="utf-8"), "old content")

  def test_daily_rotation_preserves_seven_archives(self):
    handler, = self.root.handlers
    self.assertEqual(handler.when, "MIDNIGHT")
    self.assertEqual(handler.interval, 86400)
    self.assertEqual(handler.backupCount, 7)
    for days in range(2, 11):
      day = date.today() - timedelta(days=days)
      (self.folder / f"client.jsonl.{day.isoformat()}").write_text(
        '{"event":"OLD"}\n', encoding="utf-8")
    logging.info("before rollover")
    handler.rolloverAt = int(time.mktime(date.today().timetuple()))
    handler.doRollover()
    logging.info("after rollover")
    archives = sorted(self.folder.glob("client.jsonl.*"))
    self.assertEqual(len(archives), 7)
    self.assertEqual(json.loads(archives[-1].read_text(encoding="utf-8"))["message"],
                     "before rollover")
    self.assertEqual(self.records()[0]["message"], "after rollover")

  def test_nested_success_and_failure_preserve_return_values(self):
    value = (False, {"message": "이미지 검색 실패"})

    @trace_step
    def inner():
      return value

    @trace_step
    def outer():
      return inner()

    self.assertIs(outer(), value)
    records = self.records()
    self.assertEqual([r["scope"] for r in records],
                     [["outer"], ["outer", "inner"], ["outer", "inner"], ["outer"]])
    self.assertEqual(records[2]["result"], "FAILED")
    self.assertEqual(records[2]["details"]["reason"], "이미지 검색 실패")
    self.assertGreaterEqual(records[2]["details"]["elapsed_ms"], 0)

  def test_exception_has_traceback_and_original_exception_is_raised(self):
    error = RuntimeError("serial error\n다음 줄")

    @trace_step
    def fail():
      raise error

    with self.assertRaises(RuntimeError) as caught:
      fail()
    self.assertIs(caught.exception, error)
    log_event("after", "END")
    records = self.records()
    self.assertEqual(records[1]["result"], "EXCEPTION")
    self.assertEqual(records[1]["details"]["error_type"], "RuntimeError")
    self.assertIn("RuntimeError", records[1]["traceback"])
    self.assertEqual(records[2]["scope"], [])

  def test_worker_context_isolated_and_explicit_previous_run_wins(self):
    set_context(4, "new", 444, "던전")
    log_event("recording", "END", "SAVED", run_id=3, path=Path("older.mp4"))
    thread = threading.Thread(target=lambda: log_event("recording", "WATCHDOG", run_id=2))
    thread.start()
    thread.join()
    log_event("routine", "END", "SUCCESS")
    clear_context()
    log_event("socket", "DISCONNECTED")
    records = self.records()
    self.assertEqual([r["run_id"] for r in records], [3, 2, 4, None])
    self.assertIsNone(records[0]["character_name"])
    self.assertIsNone(records[1]["character_name"])
    self.assertEqual(records[2]["character_name"], "new")
    self.assertIsNone(records[3]["routine"])

  def test_plain_warning_and_nonfinite_values_are_valid_json(self):
    logging.warning("old logging warning")
    log_event("img_matchTemplate", "END", "NOT_FOUND", scores={"a": float("nan")})
    records = self.records()
    self.assertEqual(records[0]["message"], "old logging warning")
    self.assertEqual(records[0]["level"], "WARNING")
    self.assertIsNone(records[1]["details"]["scores"]["a"])

  def test_brightness_records_measured_failure_without_extra_click_or_capture(self):
    screenshot = Mock()
    screenshot.convert.return_value = np.full((2, 2), 30, dtype=np.uint8)
    capture = Mock(return_value=screenshot)
    click = Mock()
    fn = load_functions("img_search_utils.py", ("check_brightness",), {
      "trace_step": trace_step, "log_event": log_event, "np": np,
      "pyautogui": SimpleNamespace(screenshot=capture), "randClick": click,
    })["check_brightness"]
    self.assertEqual(fn((1, 2, 3, 4), threshold=110), (False, None))
    capture.assert_called_once_with(region=(1, 2, 3, 4))
    click.assert_not_called()
    measured = next(r for r in self.records() if r["event"] == "MEASURED")
    self.assertEqual(measured["details"]["brightness"], 30.0)
    self.assertEqual(measured["details"]["threshold"], 110)

  def test_hsv_pixel_count_logged_on_negative_result(self):
    cv2 = Mock()
    cv2.cvtColor.return_value = np.zeros((2, 2, 3), dtype=np.uint8)
    cv2.inRange.return_value = np.zeros((2, 2), dtype=np.uint8)
    cv2.countNonZero.return_value = 2
    img = Mock()
    img.convert.return_value = np.zeros((2, 2, 3), dtype=np.uint8)
    grab = Mock(return_value=img)
    fn = load_functions("img_search_utils.py", ("check_hsv_pixels",), {
      "trace_step": trace_step, "log_event": log_event, "cv2": cv2, "np": np,
      "ImageGrab": SimpleNamespace(grab=grab),
    })["check_hsv_pixels"]
    self.assertEqual(fn(1, 2, 2, 2, [((40, 70, 75), (85, 255, 255))], 80), (False, None))
    grab.assert_called_once_with(bbox=(1, 2, 3, 4))
    measured = next(r for r in self.records() if r["event"] == "MEASURED")
    self.assertEqual(measured["details"]["count"], 2)
    self.assertEqual(measured["details"]["min_pixels"], 80)

  def test_scheduler_logs_rejections_without_enqueuing(self):
    queue = Mock()

    def routine(*args):
      pass

    fn = load_functions("client.py", ("button_schedule",), {
      "sio": SimpleNamespace(event=lambda func: func), "trace_step": trace_step,
      "log_event": log_event, "logging": logging, "character_list": {"A": 10},
      "button_mapping": {"사냥": routine},
      "button_func": SimpleNamespace(dungeon_base_name=lambda name: name),
      "task_queue": queue, "mainLoop": Mock(),
    })["button_schedule"]
    fn({"character_list": {}})
    fn({"사냥": [1, 2]})
    with self.assertRaises(KeyError):
      fn({"미등록": [0, 0, 0, 0, 0]})
    queue.put.assert_not_called()
    rejected = [r for r in self.records() if r["event"] == "REJECTED"]
    self.assertEqual([r["result"] for r in rejected],
                     ["INVALID_DATA", "INVALID_DATA", "UNKNOWN_BUTTON"])
    fn({"사냥": [0, 0, 0, 0, 0]})
    queue.put.assert_called_once()
    accepted = [r for r in self.records() if r["event"] == "ENQUEUE"]
    self.assertEqual(accepted[0]["details"]["targets"], ["A"])



if __name__ == "__main__":
  unittest.main()
