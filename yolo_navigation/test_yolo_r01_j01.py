import unittest
from unittest.mock import Mock

from .yolo_r01_j01 import CORRIDOR_PATTERN, MASKS, choose_gate, choose_stair, project, steering, map_approach_command, validate_start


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
    self.assertEqual([MASKS[key] for key, _ in CORRIDOR_PATTERN], [1, 9, 1])
    self.assertTrue(all(MASKS[key] & 1 for key, _ in CORRIDOR_PATTERN))
    self.assertAlmostEqual(sum(seconds for _, seconds in CORRIDOR_PATTERN), 1.5)

  def test_map_fallback_uses_fixed_duration(self):
    nav = Mock()
    nav.nearest_open.return_value = (1, 1)
    nav.progress.return_value = (0, 0.)
    nav.local_command.return_value = ('wd', 120, (1, -1), None)
    edge = {'path': [(1, 1), (2, 1), (3, 1)], 'entry_index': 1}
    grid, clearance, area, speed = Mock(), Mock(), Mock(), Mock()
    self.assertEqual(map_approach_command(nav, grid, clearance, edge, (3, 3), area, speed),
                     ('wd', 2000, (2, 1)))
    nav.local_command.assert_called_once_with(grid, clearance, (3, 3), {(2, 1)}, area, speed, set())

  def test_map_fallback_continues_at_entrance(self):
    nav = Mock()
    nav.nearest_open.return_value = (2, 1)
    nav.progress.return_value = (1, 0.)
    edge = {'path': [(1, 1), (2, 1), (3, 1)], 'entry_index': 1, 'key': 'wd'}
    self.assertEqual(map_approach_command(nav, None, None, edge, (6, 3), None, None),
                     ('wd', 2000, (2, 1)))
    nav.local_command.assert_not_called()

  def test_map_fallback_does_not_turn_back_after_entrance(self):
    nav = Mock()
    nav.nearest_open.return_value = (3, 1)
    nav.progress.return_value = (2, 3.)
    edge = {'path': [(1, 1), (2, 1), (3, 1)], 'entry_index': 1, 'key': 'wd'}
    self.assertEqual(map_approach_command(nav, None, None, edge, (9, 3), None, None),
                     ('wd', 2000, (2, 1)))
    nav.local_command.assert_not_called()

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
