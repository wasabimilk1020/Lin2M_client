import unittest
import math
from unittest.mock import Mock

from ..navigation.yolo_r01_j01 import CORRIDOR_PATTERN, MASKS, choose_gate, choose_stair, project, steering, map_approach_command, validate_start, choose_floor, floor_command, corridor_slot, near_j01


def detection(cx, y2, confidence=.6, width=90):
  return [cx - width / 2, 0, cx + width / 2, y2, confidence, 0]


class GeometryTests(unittest.TestCase):
  def test_start_accepts_any_room_cell(self):
    nav = Mock()
    room = {(1, 1), (20, 20)}
    for cell in room:
      nav.nearest_open.return_value = cell
      validate_start(nav, None, (cell[0] * 3, cell[1] * 3), room)

  def test_start_rejects_outside_room(self):
    nav = Mock()
    nav.nearest_open.return_value = (3, 3)
    with self.assertRaisesRegex(RuntimeError, 'R01 시작 방 밖'):
      validate_start(nav, None, (9, 9), {(1, 1), (2, 2)})

  def test_corridor_pattern_keeps_w_held(self):
    self.assertEqual([MASKS[key] for key, _ in CORRIDOR_PATTERN], [1, 9])
    self.assertTrue(all(MASKS[key] & 1 for key, _ in CORRIDOR_PATTERN))
    self.assertAlmostEqual(sum(seconds for _, seconds in CORRIDOR_PATTERN), .40)

  def test_map_fallback_uses_fixed_duration(self):
    nav = Mock()
    nav.nearest_open.return_value = (1, 1)
    nav.progress.return_value = (0, 0.)
    nav.local_command.return_value = ('wd', 120, (1, -1), None)
    nav.to_pixel.side_effect = lambda cell: (cell[0] * 3, cell[1] * 3)
    edge = {'path': [(1, 1), (2, 1), (3, 1)], 'entry_index': 1}
    grid, clearance, area, speed = Mock(), Mock(), Mock(), Mock()
    self.assertEqual(map_approach_command(nav, grid, clearance, edge, (3, 3), area, speed),
                     ('wd', 1000, (2, 1)))
    nav.local_command.assert_called_once_with(grid, clearance, (3, 3), {(2, 1)}, area, speed, set())

  def test_map_fallback_continues_at_entrance(self):
    nav = Mock()
    nav.nearest_open.return_value = (2, 1)
    nav.progress.return_value = (1, 0.)
    edge = {'path': [(1, 1), (2, 1), (3, 1)], 'entry_index': 1, 'key': 'wd'}
    self.assertEqual(map_approach_command(nav, None, None, edge, (6, 3), None, None),
                     ('wd', 1000, (2, 1)))
    nav.local_command.assert_not_called()

  def test_map_fallback_does_not_turn_back_after_entrance(self):
    nav = Mock()
    nav.nearest_open.return_value = (3, 1)
    nav.progress.return_value = (2, 3.)
    edge = {'path': [(1, 1), (2, 1), (3, 1)], 'entry_index': 1, 'key': 'wd'}
    self.assertEqual(map_approach_command(nav, None, None, edge, (9, 3), None, None),
                     ('wd', 1000, (2, 1)))
    nav.local_command.assert_not_called()

  def test_map_fallback_prefers_diagonal_for_logged_start(self):
    nav = Mock()
    nav.nearest_open.return_value = (80, 221)
    nav.progress.return_value = (0, 11.)
    nav.to_pixel.return_value = (274, 649)
    nav.is_open.return_value = True
    edge = {'path': [(80, 221), (91, 216)], 'entry_index': 1, 'key': 'wd'}
    area = {(221, 81): True, (220, 80): True, (220, 81): True}
    self.assertEqual(map_approach_command(nav, None, None, edge, (242, 665), area, None),
                     ('wd', 1000, (91, 216)))
    nav.local_command.assert_not_called()

  def test_map_fallback_blocked_diagonal_uses_planner(self):
    nav = Mock()
    nav.nearest_open.return_value = (80, 221)
    nav.progress.return_value = (0, 11.)
    nav.to_pixel.return_value = (274, 649)
    nav.is_open.return_value = False
    nav.local_command.return_value = ('d', 120, (1, 0), None)
    edge = {'path': [(80, 221), (91, 216)], 'entry_index': 1, 'key': 'wd'}
    self.assertEqual(map_approach_command(nav, None, None, edge, (242, 665), {}, None),
                     ('d', 1000, (91, 216)))
    nav.local_command.assert_called_once()

  def test_corridor_slots_repeat_without_releasing_w(self):
    for t, expected in [(0., 'w'), (.24, 'w'), (.26, 'wd'), (.39, 'wd'), (.41, 'w'),
                        (.64, 'w'), (.66, 'wd'), (.79, 'wd'), (.81, 'w')]:
      key, remaining = corridor_slot(t)
      self.assertEqual(key, expected)
      self.assertTrue(MASKS[key] & 1)
      self.assertGreater(remaining, 0)

  def test_floor_alignment_at_center_and_all_directions(self):
    def box(x, y):
      return [x-100, y-60, x+100, y+60, .8, 0]
    for x, y, key in [(640, 415, ''), (686, 315, 'w'), (594, 515, 's'),
                      (740, 463, 'd'), (540, 367, 'a'), (786, 363, 'wd'),
                      (494, 467, 'sa')]:
      self.assertEqual(floor_command(box(x, y))[0], key)

  def test_floor_accepts_logged_near_center(self):
    box = [544.8590698242188, 334.21856689453125, 810.7808837890625, 541.5507202148438, .83, 0]
    self.assertEqual(floor_command(box)[:2], ('', 0))

  def test_floor_rejects_edges_and_corner(self):
    for x, y in [(720, 415), (640, 463), (680, 440)]:
      box = [x-100, y-60, x+100, y+60, .8, 0]
      self.assertNotEqual(floor_command(box)[0], '')

  def test_small_floor_outside_acceptance_does_not_stop(self):
    self.assertNotEqual(floor_command([630, 395, 670, 435, .8, 0])[0], '')

  def test_floor_target_tracking_and_invalid_box(self):
    near = [540, 355, 740, 475, .5, 0]
    far = [100, 100, 300, 200, .99, 0]
    self.assertEqual(choose_floor([far, near]), near)
    self.assertEqual(choose_floor([far, near], (640, 415)), near)
    self.assertIsNone(choose_floor([far], (640, 415)))
    self.assertIsNone(choose_floor([[2, 3, 1, 4, .9, 0]]))

  def test_j01_vicinity_is_not_r01_or_early_corridor(self):
    nav = Mock()
    nav.distance.side_effect = math.dist
    edge = {'exit_index': 46}
    marker = (307, 580)
    self.assertFalse(near_j01(nav, edge, (268, 667), 5, 3., marker))
    self.assertFalse(near_j01(nav, edge, (285, 633), 21, 2.8, marker))
    self.assertTrue(near_j01(nav, edge, (294, 593), 39, 4.1, marker))
    self.assertTrue(near_j01(nav, edge, (304, 571), 45, 9., marker))
    self.assertFalse(near_j01(nav, edge, (304, 571), 45, 19., marker))

  def test_axes(self):
    self.assertEqual(project((640, 415)), (0., 0.))
    f, l = project((686, 315))
    self.assertAlmostEqual(f, 100)
    self.assertAlmostEqual(l, 0)
    f, l = project((740, 463))
    self.assertAlmostEqual(f, 0)
    self.assertAlmostEqual(l, 100)

  def test_reject_false_pairs_from_video(self):
    # 4.8s and 5.4s, left rubble / right pillar.
    self.assertIsNone(choose_gate([detection(628, 151, .51), detection(768, 333, .59)]))
    self.assertIsNone(choose_gate([detection(584, 162, .35), detection(716, 323, .63)]))

  def test_pair_from_video(self):
    # 15s, left/right doorway pillars.
    pair = choose_gate([detection(652, 270, .64), detection(900, 363, .54)])
    self.assertIsNotNone(pair)
    self.assertEqual(pair[1], (776., 316.5))
    self.assertEqual(steering(pair[1], pair[2])[0], 'wd')

  def test_single_pillar_is_not_gate(self):
    self.assertIsNone(choose_gate([detection(768, 333)]))

  def test_steering(self):
    self.assertEqual(steering((686, 315), 200)[0], 'w')
    self.assertEqual(steering((786, 363), 200)[0], 'wd')
    self.assertEqual(steering((586, 267), 200)[0], 'wa')
    self.assertEqual(steering((740, 463), 200)[0], 'd')
    self.assertEqual(steering((594, 515), 200)[0], '')

  def test_stair_behind_is_rejected(self):
    self.assertIsNone(choose_stair([[610, 490, 670, 550, .9, 0]]))

  def test_stair_anchor_and_track_reject_unrelated_pair(self):
    pillars = [detection(652, 270), detection(900, 363)]
    self.assertIsNone(choose_gate(pillars, (350, 300)))
    self.assertIsNone(choose_gate(pillars, previous=(250, 250)))


if __name__ == '__main__':
  unittest.main()
