import unittest
from unittest.mock import Mock, call, patch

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

  def test_altar_identifies_upper_torch_outside_legacy_y_window(self):
    rows = [torch(800,420,40)]
    altar = [735,195,805,360,.85,0.]
    info = {}
    self.assertIsNone(r06_exit.gate('R07',rows))
    self.assertEqual(r06_exit.gate('R07',rows,True,altar_rows=[altar],info=info),
                     (808.,600.,200.,((800.,420.),)))
    self.assertEqual(info,{'single_torch_source':'altar','matched_altar':altar})

  def test_altar_identifies_lower_torch_inside_legacy_y_window(self):
    rows = [torch(800,250,40)]
    altar = [735,340,815,510,.85,0.]
    self.assertEqual(r06_exit.gate('R07',rows,True,altar_rows=[altar]),
                     (792.,70.,200.,((800.,250.),)))

  def test_nearest_altar_wins_in_either_order(self):
    top = [735,0,810,100,.85,0.]
    bottom = [735,465,810,720,.95,0.]
    for altars in ([top,bottom],[bottom,top]):
      info = {}
      result = r06_exit.gate('R07',[torch(800,175,40)],altar_rows=altars,info=info)
      self.assertEqual(result,(808.,355.,200.))
      self.assertEqual(info['matched_altar'],top)
      result = r06_exit.gate('R07',[torch(800,400,40)],altar_rows=altars,info=info)
      self.assertEqual(result,(792.,220.,200.))
      self.assertEqual(info['matched_altar'],bottom)

  def test_unrelated_or_low_confidence_altar_keeps_legacy(self):
    rows = [torch(800,250,40)]
    for altar in ([735,500,810,720,.90,0.],[735,340,810,450,.20,0.]):
      with self.subTest(altar=altar):
        info = {}
        self.assertEqual(r06_exit.gate('R07',rows,altar_rows=[altar],info=info),
                         r06_exit.upper_torch_target(rows))
        self.assertEqual(info,{'single_torch_source':'legacy'})
    self.assertIsNone(r06_exit.gate('R07',[torch(800,500,20)],
                                    altar_rows=[[735,0,810,140,.90,0.]]))

  def test_altar_does_not_change_pair_or_replace_missing_torch(self):
    rows = [torch(640,200),torch(640,420)]
    altars = [[600,0,675,150,.85,0.],[600,500,675,720,.85,0.]]
    self.assertEqual(r06_exit.gate('R07',rows,altar_rows=altars),r06_exit.gate('R07',rows))
    self.assertIsNone(r06_exit.gate('R07',[],altar_rows=altars))
    for target in ('R12','R18'):
      self.assertEqual(r06_exit.gate(target,rows[:1],altar_rows=altars),
                       r06_exit.gate(target,rows[:1]))

  def test_altar_inference_only_for_one_r07_torch(self):
    row = torch(800,420,40)
    altar = [735,195,805,360,.85,0.]
    frame,timing = object(),{}
    with patch.object(r06_exit,'load_model') as load, patch.object(r06_exit,'predict') as predict:
      predict.return_value.boxes.data.cpu.return_value.tolist.return_value = [altar]
      for target,rows in (('R07',[]),('R07',[row,torch(800,200)]),
                          ('R07',[row,torch(800,200),torch(800,600)]),
                          ('R12',[row]),('R18',[row])):
        self.assertIsNone(r06_exit.detect_altar(frame,rows,target=target,timing=timing))
      load.assert_not_called()
      predict.assert_not_called()
      self.assertEqual(r06_exit.detect_altar(frame,[row],target='R07',timing=timing),[altar])
      load.assert_called_once_with(r06_exit.altar_weight_path(),0)
      kwargs = predict.call_args.kwargs
      self.assertIs(kwargs['source'],frame)
      self.assertEqual(kwargs['imgsz'],640)
      self.assertIs(predict.call_args.args[1],timing)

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

  def test_lower_torch_altar_alignment_completes_after_two_centered_scans(self):
    lower = torch(644,505,20)
    altar = [600,555,680,720,.85,0.]
    pair = r06_exit.gate('R07',[lower],altar_rows=[altar])
    self.assertEqual(pair,(640.,415.,100.))
    timed = Mock(side_effect=['d',None])
    observe = Mock(return_value=pair)
    approach = Mock()
    def steer(pair):
      cmd = r06_exit.correction(pair,(640,415),(1.,.48),(.46,-1.))
      return cmd[0] if cmd else ''

    r06_exit.traverse('R07',timed,observe,approach,steer,Mock(),Mock(),Mock(),
                     clock=lambda: 0.)
    self.assertEqual(observe.call_count,2)
    approach.assert_not_called()
    self.assertEqual(timed.call_args_list,[call('R07',True),call('R07',False)])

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
