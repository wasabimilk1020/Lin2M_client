import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

# Navigation imports are exercised without the game, serial port or GPU.
stubs = {name: Mock() for name in ('cv2', 'pyautogui', 'serial_comm') if name not in sys.modules}
sys.modules.update(stubs)
try:
  from waypoint_navigation import dungeon_paths as paths
  from waypoint_navigation import waypoint_click_route as dispatcher
  from dungeons.dungeon_01.navigation import waypoint_click_route as route
  from dungeons.dungeon_01.navigation import r06_exit, route_landmarks
finally:
  for name in stubs:
    sys.modules.pop(name, None)


class DungeonSelectionTest(unittest.TestCase):
  def setUp(self):
    self.temp = TemporaryDirectory()
    self.addCleanup(self.temp.cleanup)
    root = Path(self.temp.name)
    for dungeon, x in [('dungeon_01', 10), ('dungeon_02', 20)]:
      base = root / dungeon
      for folder in ('maps', 'recordings', 'refs/route_floor_refs', 'models'):
        (base / folder).mkdir(parents=True, exist_ok=True)
      (base / 'maps/r01_floor_position.json').write_text(json.dumps({'position': [x, 30]}))
      (base / 'refs/route_floor_refs/references.json').write_text(json.dumps([
        {'junction': 'J01', 'name': dungeon, 'center': [1, 2],
         'ellipse_center': [1, 2], 'axes': [1, 2], 'angle': 0}
      ]))
      (base / 'recordings/r01_j01_route.json').write_text(json.dumps({
        'segment': 'R01_J01', 'version': 1, 'duration_ms': x,
        'events': [[0, 0], [0, 1], [x, 0]]
      }))
    self.enterContext(patch.multiple(paths, DUNGEONS_DIR=root, DUNGEON_DIR=paths.DUNGEON_DIR,
                                     MAPS=paths.MAPS, RECORDINGS=paths.RECORDINGS,
                                     REFS=paths.REFS, MODELS=paths.MODELS))
    self.enterContext(patch.object(route.nav, 'load_data', side_effect=lambda:
      (paths.MAPS, None, None, None, {'R01': {'segments': {'J01': {}}}}, None)))
    self.detector = self.enterContext(patch.object(route, 'Detector',
      side_effect=lambda *args: SimpleNamespace(sift=object(), ref_dir=paths.REFS, args=args)))
    self.enterContext(patch.object(route.floor, 'FloorDetector', side_effect=lambda *args: object()))
    self.enterContext(patch.dict(sys.modules, {'ultralytics': SimpleNamespace(
      YOLO=lambda path: SimpleNamespace(path=Path(path), names=dict(enumerate(route_landmarks.NAMES))))}))
    self.addCleanup(self.clear_caches)
    route.select_dungeon('dungeon_01')

  @staticmethod
  def clear_caches():
    for loader in (route.nav.load_cached_data, route.load_live_data, route.load_live_detectors,
                   route.load_candidate_detectors, route_landmarks.model):
      loader.cache_clear()

  def check_data(self, dungeon, x):
    data = route.load_live_data()
    self.assertEqual(data[0], (x, 30))
    self.assertEqual(data[1], paths.DUNGEONS_DIR / dungeon / 'maps')
    replay = data[-1]['R01', 'J01']
    self.assertEqual(replay[0].parent, paths.RECORDINGS)
    self.assertEqual(replay[2], x)
    self.assertEqual(route.load_live_detectors()[0].ref_dir, paths.REFS)
    self.assertEqual(route.load_candidate_detectors()['J01'].args[1], paths.REFS / 'route_floor_refs')
    self.assertEqual(route_landmarks.model(0, True).path, paths.MODELS / 'r06_star_wide.pt')
    self.assertEqual(r06_exit.weight_path('R07'), paths.MODELS / 'r06_torch_r07.pt')
    self.assertEqual(r06_exit.altar_weight_path(), paths.MODELS / 'r07_altar.pt')
    return data

  def test_switch_and_return(self):
    original = self.check_data('dungeon_01', 10)
    route.select_dungeon('dungeon_01')
    self.assertIs(original, route.load_live_data())
    route.select_dungeon('dungeon_02')
    second = self.check_data('dungeon_02', 20)
    self.assertIsNot(original, second)
    route.select_dungeon('dungeon_01')
    self.check_data('dungeon_01', 10)

  def test_invalid_selection_does_not_switch(self):
    original = self.check_data('dungeon_01', 10)
    with self.assertRaises(FileNotFoundError):
      route.select_dungeon('dungeon_03')
    with self.assertRaises(ValueError):
      route.select_dungeon('../dungeon_02')
    self.assertIs(original, route.load_live_data())

  def test_live_selects_before_reading_data(self):
    with patch.object(route, 'load_live_data') as load:
      load.cache_clear = Mock()
      load.side_effect = RuntimeError('stop before movement')
      route.select_dungeon('dungeon_02')
      with self.assertRaisesRegex(RuntimeError, 'stop before movement'):
        dispatcher.live(goal='J01')
      load.assert_called_once_with()
      self.assertEqual(paths.DUNGEON_DIR.name, 'dungeon_01')

  def test_missing_dungeon_code_never_runs_dungeon_01(self):
    missing = ModuleNotFoundError(name='dungeons.dungeon_02.navigation.waypoint_click_route')
    with patch.object(route, 'live') as run, \
         patch.object(dispatcher, 'import_module', side_effect=missing):
      with self.assertRaisesRegex(FileNotFoundError, '던전 이동 코드 없음'):
        dispatcher.live(dungeon_id='dungeon_02', goal='J01')
      run.assert_not_called()
    self.assertEqual(paths.DUNGEON_DIR.name, 'dungeon_01')

  def test_future_dungeon_uses_its_own_entry_points(self):
    module = Mock()
    with patch.object(dispatcher, 'import_module', return_value=module) as importer:
      self.assertIs(dispatcher.live(goal='J01', dungeon_id='dungeon_02'), module.live.return_value)
      importer.assert_called_once_with('dungeons.dungeon_02.navigation.waypoint_click_route')
      module.live.assert_called_once_with(show_overlay=True, use_candidates=True,
                                         goal='J01', dungeon_id='dungeon_02')
      dispatcher.initialize_navigation(device=1, dungeon_id='dungeon_02')
      module.initialize_navigation.assert_called_once_with(device=1, dungeon_id='dungeon_02')

  def test_dispatch_preserves_default_startup(self):
    with patch.object(route, 'initialize_navigation') as initialize:
      dispatcher.initialize_navigation()
      initialize.assert_called_once_with(device=0, dungeon_id='dungeon_01')

  def test_dungeon_01_route_rejects_other_dungeon(self):
    with patch.object(route, 'load_live_data') as load:
      with self.assertRaisesRegex(ValueError, '지원하지 않는 던전'):
        route.live(dungeon_id='dungeon_02')
      load.assert_not_called()

  def test_new_dungeon_data_does_not_require_sift_or_replay(self):
    base = paths.DUNGEONS_DIR / 'dungeon_04'
    for folder in ('maps', 'models'):
      (base / folder).mkdir(parents=True)
    self.assertTrue(paths.select_dungeon('dungeon_04'))
    self.assertEqual(paths.MAPS, base / 'maps')
    self.assertEqual(paths.MODELS, base / 'models')

  def test_invalid_dungeon_id_rejected_before_import(self):
    with patch.object(dispatcher, 'import_module') as importer:
      with self.assertRaises(ValueError):
        dispatcher.live(dungeon_id='../dungeon_02')
      importer.assert_not_called()


if __name__ == '__main__':
  unittest.main()
