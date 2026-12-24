import math
import textwrap
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from ..navigation import yolo_r01_j01 as route
from ..navigation.obstacle_avoidance import detect_obstacles, avoid


class LeftRockTests(unittest.TestCase):
  def setUp(self):
    self.mask = np.zeros((720, 1280), np.uint8)
    self.rock = {'class_id': 1, 'confidence': .9, 'rect': [840, 205, 950, 265]}

  def test_target_near_red_reference(self):
    p = route.choose_left_rock([self.rock], self.mask)
    self.assertLess(math.dist(p, (870, 387)), 10)

  def test_no_target_for_obstacle_class(self):
    self.assertIsNone(route.choose_left_rock([dict(self.rock, class_id=0)], self.mask))

  def test_low_confidence_and_ambiguous(self):
    self.assertIsNone(route.choose_left_rock([dict(self.rock, confidence=.49)], self.mask))
    self.assertIsNone(route.choose_left_rock([self.rock, self.rock], self.mask))

  def test_clipped_or_blocked_target(self):
    self.assertIsNone(route.choose_left_rock([dict(self.rock, rect=[0, 200, 60, 260])], self.mask))
    x, y = map(round, route.choose_left_rock([self.rock], self.mask))
    self.mask[y, x] = 1
    self.assertIsNone(route.choose_left_rock([self.rock], self.mask))

  def test_both_classes_in_collision_mask(self):
    model = Mock()
    polygons = [np.array([[80, 80], [120, 80], [120, 120], [80, 120]]),
                np.array([[840, 205], [950, 205], [950, 265], [840, 265]])]
    result = Mock()
    result.masks.xy = polygons
    result.boxes.data.cpu().tolist.return_value = [[80, 80, 120, 120, .9, 0], [840, 205, 950, 265, .9, 1]]
    model.predict.return_value = [result]
    mask, boxes = detect_obstacles(model, np.zeros((720, 1280, 3), np.uint8), 0)
    self.assertEqual([b['class_id'] for b in boxes], [0, 1])
    self.assertTrue(mask[100, 100] and mask[230, 895])
    self.assertEqual(model.predict.call_count, 1)

  def run_selection(self, stair=None, gate=None, gate_count=0, rock_started=None, now=10, rock_done=False):
    # Run the actual target selection block without Windows, GPU or serial I/O.
    source = Path(route.__file__).read_text(encoding='utf-8')
    start = source.index("      target, span, kind = None, None, 'NO TARGET'")
    end = source.index('      recovery_window =', start)
    ns = dict(vars(route), stair_point=stair, gate=gate, gate_count=gate_count,
              rock_started=rock_started, rock_done=rock_done, obstacle_boxes=[self.rock],
              obstacle_mask=self.mask, seq=1, time=SimpleNamespace(monotonic=lambda: now), log=Mock())
    exec(compile(textwrap.dedent(source[start:end]), '<target_selection>', 'exec'), ns)
    return ns

  def test_rock_fallback_and_stair_priority(self):
    self.assertEqual(self.run_selection()['kind'], 'LEFT ROCK')
    self.assertEqual(self.run_selection(stair=(800, 250))['kind'], 'STAIR')
    result = self.run_selection(stair=(800, 250), rock_started=9)
    self.assertEqual(result['kind'], 'STAIR')
    self.assertTrue(result['rock_done'])

  def test_gate_priority(self):
    gate = (0, (700, 300), 200)
    self.assertEqual(self.run_selection(gate=gate, gate_count=2)['kind'], 'PILLAR GATE')
    self.assertEqual(self.run_selection(gate=gate, gate_count=1)['kind'], 'NO TARGET')

  def test_timeout_and_no_reactivation(self):
    self.assertEqual(self.run_selection(rock_started=6)['kind'], 'NO TARGET')
    self.assertTrue(self.run_selection(rock_started=6)['rock_done'])
    self.assertEqual(self.run_selection(rock_done=True)['kind'], 'NO TARGET')

  def test_shortened_lookahead_only_when_requested(self):
    # Obstacle farther away than the virtual target; regular avoidance stays conservative.
    self.mask[305:330, 681:710] = 1
    args = ('w', (670, 350), self.mask, route.PLAYER_FOOT, route.FORWARD_AXIS, route.RIGHT_AXIS)
    self.assertNotEqual(avoid(*args), 'w')
    self.assertEqual(avoid(*args, lookahead=50), 'w')


if __name__ == '__main__':
  unittest.main()
