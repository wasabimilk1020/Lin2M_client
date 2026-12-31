import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from waypoint_navigation import game_capture as capture
from waypoint_navigation import waypoint_click_route as dispatcher
from dungeons.dungeon_01.navigation import yolo_r01_j03
from dungeons.dungeon_02.navigation import waypoint_click_route as dungeon02


class FakeCapture:
  instances = []
  shape = (720,1280,4)

  def __init__(self, **kwargs):
    self.kwargs = kwargs
    self.handlers = {}
    self.stopped = threading.Event()
    self.instances.append(self)

  def event(self, handler):
    self.handlers[handler.__name__] = handler
    return handler

  def start_free_threaded(self):
    def produce():
      seq = 0
      while not self.stopped.wait(.01):
        seq += 1
        frame = np.full(self.shape, seq % 250 + 1, dtype=np.uint8)
        self.handlers['on_frame_arrived'](SimpleNamespace(frame_buffer=frame), self)
    self.thread = threading.Thread(target=produce, daemon=True)
    self.thread.start()
    return self

  def stop(self):
    self.stopped.set()
    if threading.current_thread() != self.thread:
      self.thread.join(timeout=1)


class CaptureTest(unittest.TestCase):
  def setUp(self):
    FakeCapture.instances.clear()
    self.region = (320,180,1280,720)
    self.rect = (320,180,1600,900)
    self.win = Mock()
    self.win.IsWindow.return_value = True
    self.win.IsIconic.return_value = False
    self.win.GetForegroundWindow.return_value = 123
    self.win.GetWindowRect.return_value = self.rect
    self.enterContext(patch.dict(sys.modules, {
      'win32gui': self.win,
      'windows_capture': SimpleNamespace(WindowsCapture=FakeCapture)
    }))
    self.enterContext(patch.object(capture, 'window_bounds', return_value=[('dwm', self.rect)]))
    self.legacy = self.enterContext(patch.object(capture, 'pillow_frame', return_value='legacy'))
    self.memory = self.enterContext(patch.object(capture, 'memory_snapshot', return_value={}))
    self.sleep = self.enterContext(patch.object(capture.time, 'sleep'))
    self.overlay = Mock()
    self.session = capture.YoloCapture(self.region, hwnd=123)
    self.addCleanup(self.session.close)

  def test_one_session_fresh_frames_from_multiple_threads(self):
    self.assertEqual(self.session.start()['backend'], 'wgc')
    self.assertEqual(self.session.start()['backend'], 'wgc')
    frame1 = self.session.grab(self.overlay)
    with ThreadPoolExecutor(max_workers=1) as worker:
      frame2 = worker.submit(self.session.grab, self.overlay).result(timeout=2)
    self.assertEqual(frame1.shape, (720,1280,3))
    self.assertTrue(frame1.flags.c_contiguous)
    self.assertNotEqual(frame1[0,0,0], frame2[0,0,0])
    self.assertEqual(len(FakeCapture.instances), 1)
    self.assertEqual(FakeCapture.instances[0].kwargs['window_hwnd'], 123)
    self.legacy.assert_not_called()
    self.overlay.hidden.assert_not_called()
    self.session.close()
    self.assertTrue(FakeCapture.instances[0].stopped.is_set())

  def test_memory_sampled_once_before_and_after_startup(self):
    before, after = {'system':{'ram_used_mib':100}}, {'system':{'ram_used_mib':200}}
    self.memory.side_effect = [before,after]
    info = self.session.start()
    self.assertEqual(info['backend'],'wgc')
    self.assertEqual(info['memory_before'],before)
    self.assertEqual(info['memory_after'],after)
    self.session.grab(self.overlay)
    self.assertEqual(self.session.start(),info)
    self.assertEqual(self.memory.call_count,2)
    self.assertEqual(info['attempt_count'],1)
    self.sleep.assert_not_called()

  def test_directx_failure_logs_memory_without_changing_fallback(self):
    before = {'system':{'ram_available_mib':100}}
    after = {'errors':{'windows_gpu':'counter unavailable'}}
    self.memory.side_effect = [before,after,before,after]
    with patch.object(FakeCapture, 'start_free_threaded',
                      side_effect=RuntimeError('DirectX error 0x8007000E')):
      info = self.session.start()
    self.assertEqual(info['backend'],'pillow')
    self.assertIn('0x8007000E',info['reason'])
    self.assertEqual(info['memory_before'],before)
    self.assertEqual(info['memory_after'],after)
    self.assertEqual(self.session.grab(self.overlay),'legacy')
    self.assertEqual(self.memory.call_count,4)
    self.assertEqual(info['attempt_count'],2)
    self.assertEqual(len(FakeCapture.instances),2)
    self.assertEqual([a['attempt'] for a in info['wgc_attempts']],[1,2])
    for attempt in info['wgc_attempts']:
      self.assertIn('0x8007000E',attempt['reason'])
      self.assertEqual(attempt['memory_before'],before)
      self.assertEqual(attempt['memory_after'],after)
    self.sleep.assert_called_once_with(1.)

  def test_retry_recovers_with_new_session_after_cleanup(self):
    original_start = FakeCapture.start_free_threaded

    def start(instance):
      if len(FakeCapture.instances) == 1:
        instance.shape = (716,1280,4)
      else:
        self.assertTrue(FakeCapture.instances[0].stopped.is_set())
      return original_start(instance)

    with patch.object(FakeCapture,'start_free_threaded',start):
      info = self.session.start()
    self.assertEqual(info['backend'],'wgc')
    self.assertEqual(info['attempt_count'],2)
    self.assertIn('GAME_REGION',info['wgc_attempts'][0]['reason'])
    self.assertEqual(info['wgc_attempts'][1]['backend'],'wgc')
    self.sleep.assert_called_once_with(1.)
    # A late close notification from the failed session must not affect the new one.
    FakeCapture.instances[0].handlers['on_closed']()
    self.assertEqual(self.session.grab(self.overlay).shape,(720,1280,3))
    self.legacy.assert_not_called()
    self.assertEqual(self.session.start(),info)
    self.assertEqual(len(FakeCapture.instances),2)

  def test_focus_loss_during_retry_wait_aborts(self):
    self.sleep.side_effect = lambda _: setattr(self.win.GetForegroundWindow,'return_value',456)
    with patch.object(FakeCapture,'start_free_threaded',side_effect=RuntimeError('DirectX error')):
      with self.assertRaisesRegex(RuntimeError,'비활성화'):
        self.session.start()
    self.assertEqual(len(FakeCapture.instances),1)
    self.legacy.assert_not_called()
    self.sleep.assert_called_once_with(1.)

  def test_startup_failure_falls_back_once(self):
    with patch.dict(sys.modules, {'windows_capture':None}):
      self.assertEqual(self.session.start()['backend'], 'pillow')
    self.assertEqual(self.session.grab(self.overlay), 'legacy')
    self.legacy.assert_called_once_with(self.region, self.overlay)
    self.assertEqual(self.session.start()['backend'], 'pillow')
    self.assertFalse(FakeCapture.instances)
    self.sleep.assert_called_once_with(1.)

  def test_incompatible_dimensions_close_session_and_fallback(self):
    with patch.object(FakeCapture, 'shape', (716,1280,4)), \
         patch.object(capture, 'window_bounds', return_value=[('dwm',(320,180,1600,896))]):
      self.assertEqual(self.session.start()['backend'], 'pillow')
    self.assertEqual(len(FakeCapture.instances),2)
    self.assertTrue(all(instance.stopped.is_set() for instance in FakeCapture.instances))
    self.sleep.assert_called_once_with(1.)
    self.assertEqual(self.session.grab(self.overlay),'legacy')

  def test_reported_one_pixel_short_window_preserves_wgc(self):
    bounds = [('dwm',(320,180,1599,899))]
    with patch.object(FakeCapture, 'shape', (719,1279,4)), \
         patch.object(capture, 'window_bounds', return_value=bounds):
      info = self.session.start()
      self.assertEqual(info['backend'], 'wgc')
      self.assertEqual(info['frame_shape'], [719,1279,3])
      self.assertEqual(info['shape'], [720,1280,3])
      self.assertEqual(info['bounds'], bounds)
      self.assertEqual(info['padding'], [0,0,1,1])
      self.assertEqual(self.session.grab(self.overlay).shape, (720,1280,3))
      self.legacy.assert_not_called()
      self.overlay.hidden.assert_not_called()

  def test_tolerance_preserves_desktop_pixel_coordinates(self):
    x, y, w, h = self.region
    for dx in (-2,0,2):
      for dy in (-2,0,2):
        for dw in (-3,0,3):
          for dh in (-3,0,3):
            with self.subTest(dx=dx,dy=dy,dw=dw,dh=dh):
              bounds = [('dwm',(x+dx,y+dy,x+dx+w+dw,y+dy+h+dh))]
              shape = (h+dh,w+dw,3)
              name, crop, padding = capture.region_geometry(shape,bounds,self.region)
              self.assertEqual(name,'dwm')
              frame = np.zeros(shape,dtype=np.uint8)
              frame[100-dy,200-dx] = (10,20,30)
              result = capture.region_frame(frame,crop,padding)
              self.assertEqual(result.shape,(h,w,3))
              self.assertTrue(result.flags.c_contiguous)
              np.testing.assert_array_equal(result[100,200],(10,20,30))

  def test_rejects_out_of_tolerance_incomplete_regions(self):
    x, y, w, h = self.region
    for dx,dy,dw,dh in ((3,0,0,0),(-3,0,0,0),(0,3,0,0),(0,-3,0,0),
                        (0,0,-4,0),(0,0,0,-4),(1,0,4,0),(0,1,0,4)):
      with self.subTest(dx=dx,dy=dy,dw=dw,dh=dh):
        bounds = [('dwm',(x+dx,y+dy,x+dx+w+dw,y+dy+h+dh))]
        self.assertEqual(capture.region_geometry((h+dh,w+dw,3),bounds,self.region),
                         (None,None,None))

  def test_existing_full_region_crop_unchanged(self):
    bounds = [('dwm',(310,170,1610,910))]
    name, crop, padding = capture.region_geometry((740,1300,3),bounds,self.region)
    self.assertEqual((name,crop,padding),
                     ('dwm',(slice(10,730),slice(10,1290)),(0,0,0,0)))

  def test_wrong_window_never_captures(self):
    self.win.GetForegroundWindow.return_value = 456
    with self.assertRaisesRegex(RuntimeError,'비활성화'):
      self.session.start()
    self.assertFalse(FakeCapture.instances)
    self.legacy.assert_not_called()

  def test_focus_loss_aborts_instead_of_capturing_another_window(self):
    self.session.start()
    self.win.GetForegroundWindow.return_value = 456
    with self.assertRaisesRegex(RuntimeError,'비활성화'):
      self.session.grab(self.overlay)
    self.legacy.assert_not_called()

  def test_window_size_change_aborts(self):
    self.session.start()
    self.win.GetWindowRect.return_value = (0,0,1280,720)
    with self.assertRaisesRegex(RuntimeError,'위치 또는 크기'):
      self.session.grab(self.overlay)

  def test_frame_timeout_does_not_return_a_stale_frame(self):
    self.session.start()
    FakeCapture.instances[0].stop()
    with self.assertRaisesRegex(RuntimeError,'시간 초과'):
      self.session.grab(self.overlay)
    self.legacy.assert_not_called()
    self.sleep.assert_not_called()
    self.assertEqual(len(FakeCapture.instances),1)

  def test_preview_retains_legacy_capture(self):
    self.assertEqual(self.session.grab(self.overlay),'legacy')
    self.legacy.assert_called_once_with(self.region,self.overlay)
    self.assertFalse(FakeCapture.instances)

  def test_crop_is_relative_to_window_not_desktop(self):
    name, region = capture.region_slice((740,1300,3), [('dwm',(310,170,1610,910))],self.region)
    self.assertEqual(name,'dwm')
    self.assertEqual(region,(slice(10,730),slice(10,1290)))


class RouteCaptureTest(unittest.TestCase):
  def test_dispatcher_passes_explicit_handle(self):
    module = Mock()
    with patch.object(dispatcher, 'navigation_module', return_value=module):
      dispatcher.live(goal='R04', dungeon_id='dungeon_02', hwnd=123)
    module.live.assert_called_once_with(show_overlay=True,use_candidates=True,
                                      goal='R04',dungeon_id='dungeon_02',hwnd=123)

  def test_dungeon02_forwards_handle(self):
    with patch.object(dungeon02.r01_j01,'run') as run:
      dungeon02.live(goal='R03',hwnd=123)
    run.assert_called_once_with(auto_start=True,show_overlay=True,target='R03',hwnd=123)

  def run_prefix(self, shared=None, fail=False):
    with TemporaryDirectory() as tmp:
      model = Path(tmp)/'best.pt'
      model.touch()
      session = shared or Mock()
      serial = Mock()
      with patch.dict(sys.modules,{'serial_comm':serial}), \
           patch.object(yolo_r01_j03,'FLOOR_PATH',model), \
           patch.object(yolo_r01_j03,'J02_FLOOR_PATH',Path(tmp)/'absent.pt'), \
           patch('yolo_navigation.model_cache.load_model',return_value=Mock()), \
           patch('waypoint_navigation.game_capture.YoloCapture',return_value=session) as create, \
           patch.object(yolo_r01_j03.yolo_r01_j01,'run',return_value=True) as first, \
           patch.object(yolo_r01_j03.yolo_j01_j02,'run',return_value=not fail) as second, \
           patch.object(yolo_r01_j03.yolo_j02_j03,'run',return_value=True) as third:
        result = yolo_r01_j03.run(debug_run=Path(tmp),capture_session=shared)
        self.assertEqual(result,not fail)
        for stage in (first,second) if fail else (first,second,third):
          self.assertIs(stage.call_args.kwargs['capture_session'],session)
        if fail:
          third.assert_not_called()
        if shared is None:
          create.assert_called_once()
          session.close.assert_called_once()
        else:
          create.assert_not_called()
          session.close.assert_not_called()

  def test_prefix_passes_same_session_to_all_stages(self):
    self.run_prefix()

  def test_prefix_cleans_own_session_on_failure(self):
    self.run_prefix(fail=True)

  def test_prefix_does_not_close_parent_session(self):
    self.run_prefix(shared=Mock(),fail=True)


if __name__ == '__main__':
  unittest.main()
