import unittest
from unittest.mock import Mock, call

from ..navigation import r19_exit, r19_pillars


class R19ExitTests(unittest.TestCase):
  def test_map_fallback_initial_s_then_sd(self):
    pair = [[590,190,610,210,.9,0], [790,190,810,210,.9,1]]
    actions = Mock()
    actions.observe.side_effect = [[], pair]
    actions.steer_rock.return_value = ''
    r19_exit.traverse(actions.observe, actions.set_key, actions.wait,
                      actions.check, .15, actions.log,
                      steer_rock=actions.steer_rock,
                      initial_s_seconds=r19_exit.MAP_FALLBACK_S_SECONDS)
    self.assertEqual(actions.mock_calls[:7], [
      call.check(),
      call.log({'event':'r19_passage','cue':'initial_s_timed','duration_ms':1200}),
      call.set_key('s'),
      call.wait(1.2,'s'),
      call.check(),
      call.set_key('sd'),
      call.check(),
    ])
    self.assertEqual(actions.observe.call_args_list, [call('rocks'),call('rocks')])
    actions.steer_rock.assert_called_once()
    self.assertEqual(actions.set_key.call_args_list,
                     [call('s'),call('sd'),call('sd'),call('')])

  def test_cancel_during_initial_s_releases_key(self):
    actions = Mock()
    actions.wait.side_effect = RuntimeError('cancelled')
    with self.assertRaisesRegex(RuntimeError,'cancelled'):
      r19_exit.traverse(actions.observe, actions.set_key, actions.wait,
                        actions.check, .15, actions.log,
                        steer_rock=actions.steer_rock,
                        initial_s_seconds=r19_exit.MAP_FALLBACK_S_SECONDS)
    actions.observe.assert_not_called()
    self.assertEqual(actions.set_key.call_args_list,[call('s'),call('')])

  def test_aligned_departure_starts_sd(self):
    actions = Mock()
    actions.observe.side_effect = [[], [[330,350,350,370,.9,0], [530,350,550,370,.9,1]]]
    actions.steer_rock.return_value = ''
    r19_exit.traverse(actions.observe, actions.set_key, actions.wait,
                      actions.check, .15, actions.log,
                      steer_rock=actions.steer_rock)
    self.assertEqual(actions.mock_calls[:4], [
      call.check(),
      call.log({'event':'r19_passage','cue':'initial_sd_aligned'}),
      call.set_key('sd'),
      call.check(),
    ])
    self.assertEqual(actions.set_key.call_args_list,
                     [call('sd'),call('sd'),call('')])
    self.assertEqual(actions.observe.call_args_list,[call('rocks'),call('rocks')])

  def test_pair_without_absolute_screen_bounds(self):
    for rock,pillar in [((340,200),(560,200)), ((600,360),(800,360)),
                        ((1120,30),(1240,30)), ((10,20),(210,20))]:
      with self.subTest(rock=rock,pillar=pillar):
        self.assertIsNotNone(r19_exit.rock_pillar([rock],[pillar]))

  def test_relative_pair_constraints_remain(self):
    for rock,pillar in [((600,200),(400,200)), ((100,100),(190,100)),
                        ((100,100),(510,100)), ((100,100),(300,200))]:
      with self.subTest(rock=rock,pillar=pillar):
        self.assertIsNone(r19_exit.rock_pillar([rock],[pillar]))
    self.assertIsNone(r19_exit.rock_pillar([(100,100),(150,100)],[(350,100)]))

  def test_pillar_offset_and_centering(self):
    rows = [[320,200,440,340,.9,0], [800,200,920,340,.9,0]]
    center = r19_pillars.choose(rows)
    target = r19_pillars.choose(rows,offset_y=r19_pillars.EXIT_OFFSET_Y)
    self.assertEqual(target,(center[0],center[1]+100,center[2]))
    self.assertEqual(r19_pillars.choose(rows,target,offset_y=100),target)
    self.assertEqual(r19_pillars.direction(target,center[:2],(1,0),(0,-1)),'s')
    self.assertEqual(r19_pillars.direction(target,target[:2],(1,0),(0,-1)),'')
    actions = Mock()
    actions.observe.return_value = target
    actions.steer.return_value = ''
    self.assertTrue(r19_pillars.align(actions.observe,target,actions.steer,
                                     actions.set_key,actions.wait,actions.check))
    self.assertEqual(actions.steer.call_count,2)
