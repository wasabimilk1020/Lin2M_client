import unittest
from unittest.mock import Mock, call

from ..navigation import r19_exit


class R19ExitTests(unittest.TestCase):
  def test_initial_s_then_sd_without_first_rock_detection(self):
    pair = [[590,190,610,210,.9,0], [790,190,810,210,.9,1]]
    actions = Mock()
    actions.observe.side_effect = [[], pair]
    actions.steer_rock.return_value = ''
    r19_exit.traverse(actions.observe, actions.set_key, actions.wait,
                      actions.check, .15, actions.log,
                      steer_rock=actions.steer_rock)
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
                        steer_rock=actions.steer_rock)
    actions.observe.assert_not_called()
    self.assertEqual(actions.set_key.call_args_list,[call('s'),call('')])
