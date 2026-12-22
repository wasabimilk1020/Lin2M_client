# -*- coding: utf-8 -*-
import json
import time
from datetime import datetime
from pathlib import Path

from . import dungeon_paths as data_paths

from . import c01_route as recorder

BASE = Path(__file__).resolve().parent
ROUTE_DIR = data_paths.RECORDINGS


def save_recording(source, target, events, duration):
  route = {
    'version': 1,
    'segment': '{}_{}'.format(source, target),
    'recorded_at': datetime.now().isoformat(timespec='seconds'),
    'duration_ms': duration,
    'events': events
  }
  recorder.validate_route(route)
  ROUTE_DIR.mkdir(exist_ok=True)
  path = ROUTE_DIR / ('{}_{}_route.json'.format(source.lower(), target.lower()))
  if path.exists():
    backup_dir = ROUTE_DIR / 'backups'
    backup_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backup = backup_dir / (path.stem + '_' + stamp + '.json')
    backup.write_bytes(path.read_bytes())
  temp = path.with_suffix('.tmp')
  temp.write_text(json.dumps(route, ensure_ascii=False, indent=2), encoding='utf-8')
  temp.replace(path)
  return path


def main():
  data = json.loads((data_paths.MAPS / 'waypoint_map.json').read_text(encoding='utf-8'))
  nodes = data['nodes']
  print('사용 가능한 웨이포인트:', ', '.join(sorted(nodes)))
  source = input('출발 웨이포인트: ').strip().upper()
  target = input('도착 웨이포인트: ').strip().upper()
  if source not in nodes or target not in nodes or source == target:
    raise ValueError('출발/도착 웨이포인트를 확인하세요.')
  if not any({e['from'], e['to']} == {source, target} for e in data['segments']):
    raise ValueError('지도에 직접 연결된 구간이 아닙니다.')
  print('{} -> {} 녹화'.format(source, target))
  print('출발점 중앙에 위치하고 북쪽 고정, 자동 사냥/탑승 해제, 지도 닫기.')
  print('5초 내 게임 창 활성화. F8 시작 / WASD 이동 / F9 저장 / F12 취소')
  time.sleep(5)
  keys = recorder.WindowsKeys()
  with recorder.timer_resolution():
    recorder.wait_for_start(keys)
    events, duration = recorder.record_events(keys)
  path = save_recording(source, target, events, duration)
  print('녹화 저장:', path)
  print('녹화 시간: {:.2f}초'.format(duration / 1000))


if __name__ == '__main__':
  try:
    main()
  except recorder.Cancelled as exc:
    print('녹화 취소:', exc)
  except (ValueError, OSError, RuntimeError) as exc:
    print('녹화 실패:', exc)
