import math
import unittest
from unittest.mock import Mock, call

import cv2
import numpy as np

from ..navigation.obstacle_avoidance import avoid, direction_vector, ray_clearance
from ..navigation.yolo_r01_j01 import (PLAYER_FOOT, FORWARD_AXIS, RIGHT_AXIS, approach_intent,
                            retry_map_position, validate_map_position)


class ApproachTests(unittest.TestCase):
  def test_obstacle_only_handoff_during_map_move(self):
    self.assertEqual(approach_intent(None, '', True, 'wd', True), ('OBSTACLE', 'wd'))

  def test_obstacle_only_continues_after_map_timer_expires(self):
    self.assertEqual(approach_intent(None, '', True, 'wd', False), ('OBSTACLE', 'wd'))

  def test_obstacle_only_selects_clear_direction(self):
    mask = np.zeros((720, 1280), np.uint8)
    x, y = PLAYER_FOOT
    dx, dy = direction_vector('wd', FORWARD_AXIS, RIGHT_AXIS)
    cv2.circle(mask, (round(x+60*dx), round(y+60*dy)), 18, 1, -1)
    mode, heading = approach_intent(None, '', True, 'wd', True)
    key = avoid(heading, None, mask, PLAYER_FOOT, FORWARD_AXIS, RIGHT_AXIS)
    self.assertEqual(mode, 'OBSTACLE')
    self.assertNotIn(key, ('wd', ''))
    self.assertEqual(ray_clearance(mask, PLAYER_FOOT,
                    direction_vector(key, FORWARD_AXIS, RIGHT_AXIS)), 100)

  def test_target_reacquired_after_obstacle_search(self):
    self.assertEqual(approach_intent((700, 300), 'w', True, 'wd', False), ('TARGET', 'w'))

  def test_clear_obstacle_does_not_change_heading(self):
    mask = np.zeros((720, 1280), np.uint8)
    mask[10:20, 10:20] = 1
    mode, heading = approach_intent(None, '', True, 'wd', True)
    self.assertEqual(mode, 'OBSTACLE')
    self.assertEqual(avoid(heading, None, mask, PLAYER_FOOT, FORWARD_AXIS, RIGHT_AXIS), 'wd')

  def test_nothing_detected_uses_map_or_waits_for_map(self):
    self.assertEqual(approach_intent(None, '', False, 'wd', True), ('MAP', 'wd'))
    self.assertEqual(approach_intent(None, '', False, 'wd', False), ('STOP', ''))

  def test_passed_gate_stops_for_entry_confirmation(self):
    self.assertEqual(approach_intent((600, 460), '', True, 'wd', True), ('STOP', ''))

  def test_recovery_window_finishes_before_next_handoff(self):
    self.assertEqual(approach_intent(None, '', True, 'd', True, True, True), ('MAP', 'd'))
    self.assertEqual(approach_intent(None, '', True, 'd', False, True, False), ('STOP', ''))


class MapRetryTests(unittest.TestCase):
  def setUp(self):
    self.capture, self.validate, self.log, self.check = Mock(), Mock(), Mock(), Mock()
    self.capture.return_value = (275, 638)
    self.validate.return_value = ((275, 638), 17, 2.2)

  def run_retry(self):
    return retry_map_position(self.capture, self.validate, self.log, self.check)

  def test_success_no_retry(self):
    self.assertEqual(self.run_retry(), self.validate.return_value)
    self.capture.assert_called_once()
    self.log.assert_not_called()

  def test_two_capture_failures_then_success(self):
    self.capture.side_effect = [ValueError('no marker'), ValueError('no map'), (275, 638)]
    self.assertEqual(self.run_retry(), self.validate.return_value)
    self.assertEqual(self.capture.call_count, 3)
    self.assertEqual(self.log.call_args_list, [call(1, 'no marker'), call(2, 'no map')])

  def test_invalid_coordinate_then_success(self):
    self.capture.side_effect = [(262, 460), (275, 638)]
    self.validate.side_effect = [ValueError('invalid grid'), self.validate.return_value]
    self.assertEqual(self.run_retry(), self.validate.return_value)
    self.assertEqual(self.capture.call_count, 2)

  def test_retry_limit(self):
    self.capture.side_effect = ValueError('no marker')
    with self.assertRaisesRegex(ValueError, 'no marker'):
      self.run_retry()
    self.assertEqual(self.capture.call_count, 3)
    self.assertEqual(self.log.call_count, 2)

  def test_unexpected_error_not_retried(self):
    self.capture.side_effect = RuntimeError('Arduino ACK timeout')
    with self.assertRaisesRegex(RuntimeError, 'Arduino ACK timeout'):
      self.run_retry()
    self.capture.assert_called_once()
    self.log.assert_not_called()

  def test_cancel_not_retried(self):
    self.check.side_effect = [None, ValueError('cancel')]
    with self.assertRaisesRegex(ValueError, 'cancel'):
      self.run_retry()
    self.capture.assert_called_once()
    self.log.assert_not_called()

  def test_actual_validation_of_logged_wrong_coordinate(self):
    nav = Mock()
    nav.distance.side_effect = math.dist
    edge = {'path': [(1, 1)]}
    with self.assertRaisesRegex(ValueError, '비정상 지도 위치 변화'):
      validate_map_position(nav, None, edge, {}, set(), (262, 460), (275, 638))
    nav.nearest_open.side_effect = RuntimeError('현재 위치 주변 이동 가능 격자 없음: (262, 460)')
    with self.assertRaisesRegex(ValueError, '이동 가능 격자 없음'):
      validate_map_position(nav, None, edge, {}, set(), (262, 460))
    nav.nearest_open.side_effect = None
    nav.nearest_open.return_value = (1, 1)
    nav.progress.return_value = (17, 2.2)
    with self.assertRaisesRegex(ValueError, '이동 구역 이탈'):
      validate_map_position(nav, None, edge, {(1, 1): False}, set(), (275, 638))
    self.assertEqual(validate_map_position(nav, None, edge, {(1, 1): True}, set(), (275, 638)),
                     ((275, 638), 17, 2.2))


if __name__ == '__main__':
  unittest.main()
