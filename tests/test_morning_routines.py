import ast
import copy
import logging
import random
import unittest
from itertools import count
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

# Windows/game/serial modules are stubbed so these tests can run without a game.
ROOT = Path(__file__).resolve().parents[1]


def load_functions(filename, names, namespace):
  tree = ast.parse((ROOT / filename).read_text(encoding="utf-8"))
  selected = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
  assert {node.name for node in selected} == set(names)
  exec(compile(ast.Module(body=selected, type_ignores=[]), filename, "exec"), namespace)
  return namespace


class MorningRoutineTest(unittest.TestCase):
  def setUp(self):
    self.images = Mock()
    self.images.searchImg.return_value = (True, SimpleNamespace(left=1500, top=255))
    self.images.check_brightness.return_value = (True, 100)
    self.routines = load_functions("button_func.py", ("daily", "guild", "store"), {
      "trace_step": lambda func: func,
      "img_search_utils": self.images,
      "keyboard": Mock(),
      "randClick": Mock(),
      "escKey": Mock(),
      "time": Mock(),
      "log_event": Mock(),
    })
    self.data = [33, 10, 30, 30, 4]
    self.sio = Mock()

  def test_independent_button_mapping(self):
    tree = ast.parse((ROOT / "client.py").read_text(encoding="utf-8"))
    mapping = next(node.value for node in tree.body if isinstance(node, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == "button_mapping" for t in node.targets))
    values = {key.value: value.attr for key, value in zip(mapping.keys, mapping.values)}
    self.assertEqual({k: values[k] for k in ("데일리", "혈맹", "상점")},
                     {"데일리": "daily", "혈맹": "guild", "상점": "store"})
    self.assertNotIn("모닝", values)

  def test_returns_for_independent_successes(self):
    for routine, message in (("daily", "데일리 출석 완료"),
                             ("guild", "혈맹 출석 및 기부 완료"),
                             ("store", "상점 구매 완료")):
      with self.subTest(routine=routine):
        success, result = self.routines[routine](self.sio, self.data, routine, "A", 11)
        self.assertTrue(success)
        self.assertEqual(result, {"action": "sleep", "message": message})
    self.images.caputure_image.assert_not_called()

  def test_detected_failures_have_expected_return_value(self):
    for routine, failed_image, message in (
      ("guild", "guild_chk.png", "혈맹 진입 실패"),
      ("guild", "donation.png", "일괄기부 실패"),
      ("store", "exchange.png", "교환소 클릭 실패"),
      ("store", "allBuy.png", "일괄구매 실패"),
    ):
      with self.subTest(routine=routine, failed_image=failed_image):
        self.images.searchImg.side_effect = lambda image, **kwargs: (image != failed_image, None)
        self.assertEqual(self.routines[routine](self.sio, self.data, routine, "A", 11),
                         (False, {"message": message}))
    self.images.searchImg.side_effect = None
    self.images.check_brightness.return_value = (False, None)
    self.assertEqual(self.routines["guild"](self.sio, self.data, "혈맹", "A", 11),
                     (False, {"message": "출석 실패"}))

  def test_mainloop_records_individual_success_and_failure(self):
    sleep = Mock(return_value=(True, "사냥 중"))
    start_recording = Mock(side_effect=[object(), object(), object()])
    stop_recording = Mock()
    log_events = Mock()
    main = load_functions("mainloop.py", ("mainLoop",), {
      "win32gui": SimpleNamespace(IsWindow=lambda handle: True),
      "img_search_utils": self.images,
      "waking_from_sleep": SimpleNamespace(wake_and_recover=Mock(return_value=(True, ""))),
      "go_to_sleep_and_huntingChk": sleep,
      "copy": copy,
      "logging": logging,
      "_run_counter": count(1),
      "log_event": log_events,
      "_NO_HUNTING_RECOVERY": (),
      "set_context": Mock(),
      "clear_context": Mock(),
      "random": random,
      "serial_comm": Mock(),
      "start_recording": start_recording,
      "stop_recording": stop_recording,
      "get_account": SimpleNamespace(minimize_other_windows=Mock(), getWindow=Mock(return_value=(True, ""))),
      "time": SimpleNamespace(sleep=Mock(), perf_counter=lambda: 1.),
      "ERR_MSG": 0,
      "STATUS_MSG": 1,
    })["mainLoop"]
    # Blood clan fails; the pre-queued shop still executes.
    self.images.check_brightness.return_value = (False, None)
    for button, routine in (("데일리", "daily"), ("혈맹", "guild"), ("상점", "store")):
      main(self.sio, self.routines[routine], self.data, [("A", 11)], button)
    results = [c.args[1] for c in self.sio.emit.call_args_list if c.args[0] == "execution_result"]
    self.assertEqual([(r["button_name"], r["result"]) for r in results],
                     [("데일리", "SUCCESS"), ("혈맹", "ROUTINE_FAILED"), ("상점", "SUCCESS")])
    self.assertEqual(results[1]["message"], "출석 실패")
    ends = [c for c in log_events.call_args_list if c.args[:2] == ("mainLoop", "RUN_END")]
    self.assertEqual([c.args[2] for c in ends], ["SUCCESS", "ROUTINE_FAILED", "SUCCESS"])
    self.assertEqual(ends[1].kwargs["phase"], "routine")
    self.assertEqual(ends[1].kwargs["message"], "출석 실패")
    self.assertEqual(sleep.call_count, 2)
    self.assertEqual(start_recording.call_count, 3)
    self.assertEqual([c.args[2] for c in stop_recording.call_args_list],
                     ["SUCCESS", "ROUTINE_FAILED", "SUCCESS"])
    self.images.caputure_image.assert_not_called()


if __name__ == "__main__":
  unittest.main()
