# -*- coding: utf-8 -*-
"""Lin2M: apply the YOLO -> recorded waypoint integration to the project root."""
import argparse
import hashlib
from pathlib import Path

BASE_HASHES = {
  'waypoint_navigation/waypoint_click_route.py': '29e0c63cbe78c7499d537d80269632ef243dabbc',
  'yolo_navigation/yolo_r01_j01.py': '125e2d9595e31cd8a4645b445c628e8682050985',
  'yolo_navigation/yolo_j01_j02.py': '30110be6bb7138f00131ee1e876f9c397e7dfcf7',
  'yolo_navigation/yolo_j02_j03.py': 'a050a0e1dc1e443527ad4a351fb4b3c492547a3e',
  'yolo_navigation/yolo_r01_j03.py': '5395de5616c0f011a41b61dccf214a365ae4a997',
}


def blob_sha(data):
  return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()


def replace(source, old, new, count=1):
  if source.count(old) != count:
    raise ValueError(f'수정 위치 불일치: {old[:100]!r}')
  return source.replace(old, new)


def update_stage(source, first=False):
  if first:
    source = replace(source,
      'def run(preview=False, device=0, shared_floor=None, keep_serial=False):',
      'def run(preview=False, device=0, shared_floor=None, keep_serial=False,\n'
      '        auto_start=False, show_overlay=True):')
    source = replace(source,
      '''      print('게임 창 활성화 후 F8 시작, F12 중단. 다른 시리얼 사용 프로그램은 종료하세요.')
      overlay.show('READY', 'R01 room | F8 start | F12 stop')
      recorder.wait_for_start(keys)''',
      '''      if auto_start:
        print('R01 -> J01 자동 이동 시작. F12 중단.')
        keys.check()
      else:
        print('게임 창 활성화 후 F8 시작, F12 중단. 다른 시리얼 사용 프로그램은 종료하세요.')
        overlay.show('READY', 'R01 room | F8 start | F12 stop')
        recorder.wait_for_start(keys)''')
  else:
    source = replace(source,
      'def run(preview=False, device=0, weights=None, auto_start=False, shared_floor=None, keep_serial=False):',
      'def run(preview=False, device=0, weights=None, auto_start=False, shared_floor=None,\n'
      '        keep_serial=False, show_overlay=True):')
  source = replace(source, '  overlay = Overlay(GAME_REGION)',
                           '  overlay = Overlay(GAME_REGION, enabled=show_overlay)')
  source = replace(source, '    if overlay.proc is None:',
                           '    if show_overlay and overlay.proc is None:', count=2)
  return source


def update_integrated(source):
  source = replace(source, 'def run(device=0):',
    "def run(device=0, stop_at='J03', auto_start=False, show_overlay=True, keep_serial=False):")
  source = replace(source, '  floor_path = Path(__file__)',
    '''  stage_count = {'J01': 1, 'J02': 2, 'J03': 3}.get(stop_at)
  if stage_count is None:
    raise ValueError(f'지원하지 않는 YOLO 종료 지점: {stop_at}')

  floor_path = Path(__file__)''')
  source = replace(source, "('R01 -> J01', yolo_r01_j01.run, {}),",
    "('R01 -> J01', yolo_r01_j01.run, {'auto_start': auto_start}),")
  source = replace(source, '    for route, stage, options in stages:',
                           '    for route, stage, options in stages[:stage_count]:')
  source = replace(source,
    '      if stage(device=device, shared_floor=shared_floor, keep_serial=True, **options) is not True:',
    '''      if stage(device=device, shared_floor=shared_floor, keep_serial=True,
               show_overlay=show_overlay, **options) is not True:''')
  source = replace(source, "    print('[ROUTE] COMPLETE R01 -> J03', flush=True)",
                           "    print(f'[ROUTE] COMPLETE R01 -> {stop_at}', flush=True)")
  source = replace(source, '  finally:\n    close_serial()',
                           '  finally:\n    if not keep_serial:\n      close_serial()')
  return source


def update_waypoint(source):
  source = replace(source,
    '''def run_sequence(routes, align, replay):
  align('R01',False)''',
    '''def yolo_prefix_length(routes):
  prefix = (('R01','J01'), ('J01','J02'), ('J02','J03'))
  count = 0
  for route, segment in zip(routes,prefix):
    if tuple(route[:2]) != segment:
      break
    count += 1
  return count


def run_sequence(routes, align, replay, start_aligned=False):
  if not start_aligned:
    align('R01',False)''')
  source = replace(source,
    '  route_path,routes,route_files = select_route(recordings,goal)\n',
    '''  route_path,routes,route_files = select_route(recordings,goal)
  yolo_count = yolo_prefix_length(routes)
  yolo_target = routes[yolo_count-1][1] if yolo_count else None
  replay_routes = routes[yolo_count:]
''')
  source = replace(source,
    '''  detector,junction_detector = load_live_detectors()
  candidate_detectors = load_candidate_detectors() if use_candidates else {}''',
    '''  detector = junction_detector = None
  candidate_detectors = {}
  if replay_routes or not yolo_count:
    detector,junction_detector = load_live_detectors()
    candidate_detectors = load_candidate_detectors() if use_candidates else {}''')
  source = replace(source, '  overlay = Overlay(GAME_REGION,enabled=show_overlay)',
    '  overlay = Overlay(GAME_REGION,enabled=show_overlay and not yolo_count)')
  source = replace(source,
    "         'map_targets':map_targets,'video_candidates':use_candidates,",
    "         'map_targets':map_targets,'video_candidates':use_candidates,\n"
    "         'yolo_target':yolo_target,'replay_route_files':route_files[yolo_count:],")
  source = replace(source,
    '''    mouseWheel(10, 1)
    run_sequence(routes,align,replay)''',
    '''    mouseWheel(10, 1)
    if yolo_count:
      from yolo_navigation.yolo_r01_j03 import run as run_yolo
      # Use the same final zoom as the original replay after R01 alignment.
      mouseWheel(-15, 0.5)
      keys.check()
      log({'event':'yolo_start','target':yolo_target})
      if run_yolo(stop_at=yolo_target,auto_start=True,show_overlay=show_overlay,
                  keep_serial=True) is not True:
        raise RuntimeError(yolo_target+' YOLO 이동 실패')
      keys.check()
      log({'event':'yolo_complete','target':yolo_target})
      if replay_routes:
        overlay = Overlay(GAME_REGION,enabled=show_overlay)
        log({'event':'replay_handoff','source':yolo_target,
             'target':replay_routes[0][1]})
    run_sequence(replay_routes,align,replay,start_aligned=bool(yolo_count))''')
  return source


def transform(name, source):
  if name.endswith('waypoint_click_route.py'):
    return update_waypoint(source)
  if name.endswith('yolo_r01_j03.py'):
    return update_integrated(source)
  return update_stage(source, first=name.endswith('yolo_r01_j01.py'))


def prepare(root):
  changes = {}
  for name, expected in BASE_HASHES.items():
    path = root / name
    raw = path.read_bytes()
    lf = raw.replace(b'\r\n', b'\n')
    if blob_sha(lf) != expected:
      raise RuntimeError(f'원본 버전 불일치: {name}\n'
                         '최신 GitHub 원본과 일치하지 않아 수정하지 않습니다.')
    source = lf.decode('utf-8')
    updated = transform(name, source)
    compile(updated, str(path), 'exec')
    changes[path] = (raw, updated.encode('utf-8'))
  return changes


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument('--root', type=Path, default=Path.cwd())
  parser.add_argument('--check', action='store_true', help='원본 검사와 문법 확인만 수행')
  args = parser.parse_args()
  root = args.root.resolve()
  changes = prepare(root)
  for path in changes:
    print('검사 완료:', path.relative_to(root))
  if args.check:
    return 0
  backup = root / '_backup_before_hybrid_navigation'
  if backup.exists():
    raise FileExistsError(f'기존 백업 폴더를 이동한 뒤 실행하세요: {backup}')
  for path, (raw, _) in changes.items():
    dest = backup / path.relative_to(root)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(raw)
  try:
    for path, (_, data) in changes.items():
      path.write_bytes(data)
  except BaseException:
    for path, (raw, _) in changes.items():
      path.write_bytes(raw)
    raise
  print('통합 수정 완료. 원본 백업:', backup)
  return 0


if __name__ == '__main__':
  raise SystemExit(main())
