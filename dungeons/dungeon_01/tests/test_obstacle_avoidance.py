import unittest
from ..paths import DATASET
from unittest.mock import Mock

import cv2
import numpy as np

from ..navigation.obstacle_avoidance import avoid, direction_vector, ray_clearance
from ..navigation.yolo_r01_j01 import PLAYER_FOOT, FORWARD_AXIS, RIGHT_AXIS, map_approach_command


class ObstacleTests(unittest.TestCase):
  def setUp(self):
    self.mask = np.zeros((720, 1280), np.uint8)

  def direction(self, key):
    return direction_vector(key, FORWARD_AXIS, RIGHT_AXIS)

  def select(self, key, target, excluded=()):
    return avoid(key, target, self.mask, PLAYER_FOOT, FORWARD_AXIS, RIGHT_AXIS, excluded)

  def block_direction(self, key):
    dx, dy = self.direction(key)
    x, y = PLAYER_FOOT
    cv2.circle(self.mask, (round(x+60*dx), round(y+60*dy)), 18, 1, -1)

  def test_unobstructed_keeps_steering(self):
    self.assertEqual(self.select('wd', (900, 300)), 'wd')
    self.assertEqual(self.select('', None), '')

  def test_left_platform_detour(self):
    self.block_direction('wa')
    chosen = self.select('wa', (530, 220))
    self.assertNotIn(chosen, ('wa', ''))
    self.assertEqual(ray_clearance(self.mask, PLAYER_FOOT, self.direction(chosen)), 100)

  def test_right_platform_detour(self):
    self.block_direction('wd')
    chosen = self.select('wd', (900, 320))
    self.assertNotIn(chosen, ('wd', ''))
    self.assertEqual(ray_clearance(self.mask, PLAYER_FOOT, self.direction(chosen)), 100)

  def test_no_clear_direction_stops(self):
    self.mask[:] = 1
    self.assertEqual(self.select('wd', (900, 320)), '')

  def test_near_edge_allows_escape_only(self):
    self.mask[400:431, 630:651] = 1
    self.assertEqual(ray_clearance(self.mask, PLAYER_FOOT, (1, 0)), 100)
    self.mask[400:431, 680:701] = 1
    self.assertLess(ray_clearance(self.mask, PLAYER_FOOT, (1, 0)), 100)

  def test_excluded_recovery_direction(self):
    self.block_direction('w')
    chosen = self.select('w', (700, 300), ('wd',))
    self.assertNotIn(chosen, ('w', 'wd', ''))

  def test_logged_collision_frame_label(self):
    # A manually labeled footprint, not a trained-model inference test.
    label = DATASET/'obstacle_v1'/'labels'/'val'/'0036_raw.txt'
    for line in label.read_text().splitlines():
      polygon = np.array(list(map(float, line.split()[1:]))).reshape(-1, 2)*[1280, 720]
      cv2.fillPoly(self.mask, [np.rint(polygon).astype(np.int32)], 1)
    self.mask = cv2.dilate(self.mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25)))
    self.assertLess(ray_clearance(self.mask, PLAYER_FOOT, self.direction('wd')), 100)
    self.assertEqual(self.select('wd', (1149, 486)), 'd')

  def test_recovery_skips_blocked_diagonal(self):
    nav = Mock()
    nav.nearest_open.return_value = (1, 1)
    nav.progress.return_value = (0, 0.)
    nav.to_pixel.return_value = (9, 0)
    nav.local_command.return_value = ('d', 120, (1, 0), None)
    edge = {'path': [(1, 1), (3, 0)], 'entry_index': 1, 'key': 'wd'}
    self.assertEqual(map_approach_command(nav, None, None, edge, (3, 3), {}, {}, 'wd'), ('d', 1000, (3, 0)))
    nav.local_command.assert_called_once()

  def test_recovery_blocks_cardinal_edge(self):
    nav = Mock()
    nav.nearest_open.return_value = (1, 1)
    nav.progress.return_value = (0, 0.)
    nav.to_pixel.return_value = (9, 0)
    nav.direction_for.return_value = (1, 0)
    nav.local_command.return_value = ('w', 120, (0, -1), None)
    edge = {'path': [(1, 1), (3, 0)], 'entry_index': 1, 'key': 'wd'}
    self.assertEqual(map_approach_command(nav, None, None, edge, (3, 3), {}, {}, 'd')[0], 'w')
    self.assertEqual(nav.local_command.call_args.args[-1], {((1, 1), (2, 1))})


if __name__ == '__main__':
  unittest.main()
