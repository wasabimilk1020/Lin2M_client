import unittest
from unittest.mock import Mock, call

from ..navigation import r06_exit


def torch(x, y, height=40, conf=.85):
  return [x-20, y-height/2, x+20, y+height/2, conf, 0.]


class R07GateTests(unittest.TestCase):
  def test_pair_from_failed_scan(self):
    rows = [torch(824.51,341.14,48.51),torch(793.62,143.59,49.38)]
    result = r06_exit.gate('R07',rows,with_centers=True)
    self.assertAlmostEqual(result[0],809.065)
    self.assertAlmostEqual(result[1],242.365)
    self.assertAlmostEqual(result[2],199.95,places=0)
    self.assertEqual(result[3],((793.62,143.59),(824.51,341.14)))

  def test_lower_torch_can_be_below_single_torch_window(self):
    result = r06_exit.gate('R07',[torch(640,325),torch(640,505)])
    self.assertEqual(result,(640.,415.,180.))

  def test_single_torch_keeps_existing_target(self):
    rows = [torch(640,325,20)]
    self.assertEqual(r06_exit.gate('R07',rows,True),
                     r06_exit.upper_torch_target(rows,True))
    self.assertIsNone(r06_exit.gate('R07',[torch(640,505)]))

  def test_missing_and_ambiguous_torches(self):
    self.assertIsNone(r06_exit.gate('R07',[]))
    self.assertIsNone(r06_exit.gate('R07',[torch(640,200),torch(640,400),torch(640,600)]))

  def test_pair_has_no_distance_or_vertical_layout_limit(self):
    for upper,lower,center in (
        ((640,200),(840,210),(740.,205.)),
        ((640,200),(640,240),(640.,220.)),
        ((640,120),(640,600),(640.,360.))):
      with self.subTest(upper=upper,lower=lower):
        result = r06_exit.gate('R07',[torch(*upper),torch(*lower)])
        self.assertEqual(result[:2],center)

  def test_other_exit_selection_unchanged(self):
    rows = [torch(640,200),torch(840,210)]
    for target in ('R12','R18'):
      self.assertEqual(r06_exit.gate(target,[rows[0]]),(640.,200.,0))
      x,y,span = r06_exit.gate(target,rows)
      self.assertEqual(x,740.)
      self.assertAlmostEqual(y,205+.30*span)


class R07TraverseTests(unittest.TestCase):
  def run_traverse(self, frames, map_outcome='entry_arrived'):
    timed = Mock(side_effect=['d',None])
    observe = Mock(side_effect=[r06_exit.gate('R07',rows) for rows in frames])
    approach = Mock(return_value=map_outcome)

    def steer(pair):
      cmd = r06_exit.correction(pair,(640,415),(1.,.48),(.46,-1.))
      return cmd[0] if cmd else ''

    r06_exit.traverse('R07',timed,observe,approach,steer,Mock(),Mock(),Mock(),clock=lambda: 0.)
    self.assertEqual(timed.call_args_list,[call('R07',True),call('R07',False)])
    return observe,approach

  def test_switch_modes_without_extra_reset(self):
    upper = torch(640,325,20)
    lower = torch(640,505,20)
    for frames in ([[upper,lower],[upper]],[[upper],[upper,lower]]):
      with self.subTest(frames=frames):
        observe,approach = self.run_traverse(frames)
        self.assertEqual(observe.call_count,2)
        approach.assert_not_called()

  def test_detection_alone_does_not_complete(self):
    upper,lower = torch(800,140),torch(830,340)
    centered = [torch(640,325,20),torch(640,505,20)]
    observe,approach = self.run_traverse([[upper,lower],centered,centered])
    self.assertEqual(observe.call_count,3)
    approach.assert_not_called()

  def test_missing_torches_allow_map_entry(self):
    observe,approach = self.run_traverse([[],[],[]])
    self.assertEqual(observe.call_count,3)
    approach.assert_called_once_with('R07')

  def test_map_movement_continues_until_entry_arrival(self):
    for target in ('R07','R12','R18'):
      with self.subTest(target=target):
        timed = Mock(side_effect=['d',None])
        observe = Mock(return_value=None)
        approach = Mock(side_effect=[True,True,'entry_arrived'])
        r06_exit.traverse(target,timed,observe,approach,Mock(),Mock(),Mock(),Mock(),clock=lambda: 0.)
        self.assertEqual(approach.call_args_list,[call(target)]*3)
        self.assertEqual(observe.call_count,9)
        self.assertEqual(timed.call_args_list,[call(target,True),call(target,False)])


if __name__ == '__main__':
  unittest.main()
