# -*- coding: utf-8 -*-
import heapq
import json
import math
from pathlib import Path

from . import dungeon_paths as data_paths
from functools import lru_cache

import cv2
import numpy as np

from . import waypoint_position as position
from .settings import MAP_REGION

BASE_DIR = Path(__file__).resolve().parent
INITIAL_SPEED = 10.0
MAX_MOVE_MS = 1500
EDGE_MOVE_MS = 3000
MAX_SINGLE_PATTERN_MS = 10000
MIN_MOVE_MS = 120
MOVE_SETTLE = 0.5
MAX_POSITION_RETRIES = 2
POSITION_MAX_SPEED = 30.0
POSITION_MARGIN = 15.0
MAX_SNAP_PX = 9.0
EXIT_PADDING_CELLS = 3
MAX_PATTERN_REPEATS = 10
CELL_SIZE = 3
DIRECTIONS = {(0, -1): 'w', (0, 1): 's', (-1, 0): 'a', (1, 0): 'd'}
DIAGONAL_DIRECTIONS = {(1, -1): 'wd', (-1, -1): 'wa', (1, 1): 'sd', (-1, 1): 'sa'}
MOVE_DIRECTIONS = dict(DIRECTIONS)
MOVE_DIRECTIONS.update(DIAGONAL_DIRECTIONS)


def distance(a, b):
  return math.hypot(a[0] - b[0], a[1] - b[1])


def to_grid(pixel):
  return (int(pixel[0]) // CELL_SIZE, int(pixel[1]) // CELL_SIZE)


def to_pixel(node):
  return tuple(v * CELL_SIZE + CELL_SIZE // 2 for v in node)


def is_open(grid, node):
  x, y = node
  h, w = grid.shape
  return 0 <= x < w and 0 <= y < h and grid[y, x] == 0


def nearest_open(grid, current):
  start = to_grid(current)
  if is_open(grid, start):
    return start
  x, y = start
  candidates = [(nx, ny) for ny in range(y - 3, y + 4)
                for nx in range(x - 3, x + 4)
                if is_open(grid, (nx, ny)) and distance(to_pixel((nx, ny)), current) <= MAX_SNAP_PX]
  if not candidates:
    raise RuntimeError('현재 위치 주변 이동 가능 격자 없음: {}'.format(current))
  return min(candidates, key=lambda n: distance(to_pixel(n), current))


def restore(parent, current):
  path = [current]
  while current in parent:
    current = parent[current]
    path.append(current)
  return path[::-1]


def grid_search(grid, clearance, start, goals, allowed=None, blocked=None):
  # 복수 목표일 경우 Dijkstra, 단일 목표일 경우 A*. 비용은 통로 중앙 선호.
  goals = set(goals)
  if not goals or not is_open(grid, start):
    return None
  blocked = blocked or set()
  target = next(iter(goals)) if len(goals) == 1 else None

  def heuristic(p):
    return abs(p[0] - target[0]) + abs(p[1] - target[1]) if target else 0

  queue = [(heuristic(start), 0.0, start)]
  costs = {start: 0.0}
  parent = {}
  while queue:
    _, cost, current = heapq.heappop(queue)
    if cost != costs[current]:
      continue
    if current in goals:
      return restore(parent, current)
    x, y = current
    for dx, dy in DIRECTIONS:
      n = (x + dx, y + dy)
      if not is_open(grid, n) or (current, n) in blocked:
        continue
      if allowed is not None and not allowed[n[1], n[0]]:
        continue
      g = cost + 1.0 + 2.0 / max(1.0, float(clearance[n[1], n[0]]))
      if g < costs.get(n, float('inf')):
        costs[n] = g
        parent[n] = current
        heapq.heappush(queue, (g + heuristic(n), g, n))
  return None


def graph_astar(nodes, graph, start, goal):
  def heuristic(n):
    return distance(nodes[n]['pixel'], nodes[goal]['pixel'])
  queue = [(heuristic(start), 0.0, start)]
  costs = {start: 0.0}
  parent = {}
  while queue:
    _, cost, current = heapq.heappop(queue)
    if cost != costs[current]:
      continue
    if current == goal:
      return restore(parent, current)
    for n, length in graph[current].items():
      g = cost + length
      if g < costs.get(n, float('inf')):
        costs[n] = g
        parent[n] = current
        heapq.heappush(queue, (g + heuristic(n), g, n))
  return None


def straight_goal_path(grid, start, goals, target, allowed=None, blocked=None):
  # 경유지 도착 영역까지 직진 가능하면 불필요한 축 정렬을 생략한다.
  blocked = blocked or set()
  candidates = []
  for dx, dy in DIRECTIONS:
    path = [start]
    x, y = start
    while True:
      n = (x + dx, y + dy)
      if not is_open(grid, n) or ((x, y), n) in blocked:
        break
      if allowed is not None and not allowed[n[1], n[0]]:
        break
      path.append(n)
      if n in goals:
        candidates.append((distance(to_pixel(n), target), len(path), path[:]))
      x, y = n
  if not candidates:
    return None
  return min(candidates, key=lambda p: (p[0], p[1]))[2]


def next_command(path, current, speed):
  a, b = path[:2]
  dx, dy = b[0] - a[0], b[1] - a[1]
  end = b
  for p, q in zip(path[1:], path[2:]):
    if (q[0] - p[0], q[1] - p[1]) != (dx, dy):
      break
    end = q
  tx, ty = to_pixel(end)
  forward = (tx - current[0]) * dx + (ty - current[1]) * dy
  ms = max(MIN_MOVE_MS, min(MAX_MOVE_MS, int(round(1000 * forward / speed))))
  return DIRECTIONS[(dx, dy)], ms, (dx, dy)


def load_data():
  full_map = cv2.imread(str(data_paths.MAPS / 'merged_map.png'))
  mask = cv2.imread(str(data_paths.MAPS / 'map_mask.png'), cv2.IMREAD_GRAYSCALE)
  grid = np.load(str(data_paths.MAPS / 'map_grid.npy'), allow_pickle=False)
  with open(str(data_paths.MAPS / 'waypoint_map.json'), encoding='utf-8') as f:
    data = json.load(f)
  with open(str(data_paths.MAPS / 'movement_config.json'), encoding='utf-8') as f:
    movement_config = json.load(f)
  expected = {e['from'] + '_' + e['to'] for e in data['segments'] if 'key' in e}
  if not isinstance(movement_config, dict) or set(movement_config) != expected:
    raise ValueError('movement_config.json의 통로 이름이 지도와 일치하지 않음')
  if full_map is None or mask is None or tuple(full_map.shape[:2][::-1]) != tuple(data['map_size_px']):
    raise ValueError('지도 크기 불일치')
  if data['cell_size_px'] != CELL_SIZE or mask.shape != full_map.shape[:2] or grid.shape != tuple((v + 2) // 3 for v in mask.shape):
    raise ValueError('그리드 크기 불일치')
  nodes = {n: dict(v, segments={}) for n, v in data['nodes'].items()}
  nodes['R01']['start_cells'] = {tuple(p) for p in data['start_cells']}
  # Legacy dungeon_01 map metadata; new maps can supply per-room exit targets.
  exit_targets = dict(data.get('room_exit_targets', {}))
  if 'r06_exit_targets' in data:
    exit_targets['R06'] = data['r06_exit_targets']
  for room, targets in exit_targets.items():
    nodes[room]['exit_targets'] = targets
  graph = {n: {} for n in nodes}
  parents = set()
  for raw in data['segments']:
    a, b = raw['from'], raw['to']
    if b == 'R01' or b in parents:
      raise ValueError('단방향 지도 연결 오류: ' + b)
    parents.add(b)
    e = dict(raw, source=a, target=b, path=[tuple(p) for p in raw['path']])
    for k in ('entry', 'exit'):
      if k in e:
        e[k] = {tuple(p) for p in e[k]}
    e['turn_exits'] = {n: {tuple(p) for p in cells} for n, cells in e.get('turn_exits', {}).items()}
    cells = set(e['path']) | e.get('entry', set()) | e['exit']
    for gate in e['turn_exits'].values():
      cells |= gate
    if not all(is_open(grid, p) for p in cells) or not e['exit']:
      raise ValueError('이동 불가 판정 영역: ' + e['id'])
    if 'key' in e:
      name = a + '_' + b
      settings = movement_config[name]
      if not isinstance(settings, dict):
        raise ValueError('잘못된 이동 설정: ' + name)
      pattern = settings.get('pattern')
      repeats = settings.get('repeats')
      if (not isinstance(pattern, list) or not 1 <= len(pattern) <= 2
          or any(not isinstance(item, list) or len(item) != 2
                 or item[0] not in MOVE_DIRECTIONS.values()
                 or type(item[1]) is not int or not 1 <= item[1] <= (3000 if len(item[0]) > 1 else MAX_SINGLE_PATTERN_MS)
                 for item in pattern)
          or pattern[0][0] != e['key']
          or type(repeats) is not int or not 1 <= repeats <= MAX_PATTERN_REPEATS
          or (len(pattern) == 1 and repeats != 1)):
        raise ValueError('잘못된 이동 패턴: ' + name)
      e['movement_pattern'] = pattern
      e['pattern_repeats'] = repeats
    e['exit_accept'] = expand_exit(grid, e, e['exit'])
    e['turn_accept'] = {n: expand_exit(grid, e, cells, n) for n, cells in e['turn_exits'].items()}
    if nodes[b]['kind'] == 'room':
      nodes[b]['arrival_segment'] = e
    if nodes[a]['kind'] == 'room' and a != 'R01' and 'entry' in e:
      e['entry_lane'] = room_entry_lane(grid, nodes[a], e)
    nodes[a]['segments'][b] = e
    graph[a][b] = (len(e['path']) - 1) * CELL_SIZE
  if any(not graph_astar(nodes, graph, 'R01', n) for n in nodes):
    raise ValueError('입구에서 접근 불가한 노드가 있음')
  clearance = cv2.distanceTransform((grid == 0).astype(np.uint8), cv2.DIST_L2, 5)
  return full_map, mask, grid, clearance, nodes, graph


@lru_cache(maxsize=1)
def load_cached_data():
  return load_data()


def path_area(grid, path, radius=4):
  area = np.zeros(grid.shape, np.uint8)
  for x, y in path:
    area[y, x] = 1
  return cv2.dilate(area, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*radius+1,2*radius+1))).astype(bool)


def progress(path, current):
  i = min(range(len(path)), key=lambda j: distance(to_pixel(path[j]), current))
  return i, distance(to_pixel(path[i]), current)


def exit_goals(grid, nodes, e, following):
  return e['turn_exits'].get(following, e['exit'])


def expand_exit(grid, e, goals, following=None):
  # 이동 목표는 그대로 두고, 탈출 판정만 진행 방향과 측면으로 넓힌다.
  key = e.get('turn_keys', {}).get(following, e.get('turn_key'))
  if key:
    dx, dy = direction_for(key)
  else:
    path = e['path']
    a, b = path[max(0, e['exit_index'] - 4)], path[e['exit_index']]
    dx, dy = b[0] - a[0], b[1] - a[1]
  h, w = grid.shape
  result = set(goals)
  r = EXIT_PADDING_CELLS
  for x, y in goals:
    for oy in range(-r, r + 1):
      for ox in range(-r, r + 1):
        nx, ny = x + ox, y + oy
        if ox*ox + oy*oy > r*r or ox*dx + oy*dy < 0:
          continue
        if not (0 <= nx < w and 0 <= ny < h):
          continue
        # 실제 이동 가능 위치는 입구 쪽으로 판정을 확장하지 않는다.
        if is_open(grid, (nx, ny)):
          i, _ = progress(e['path'], to_pixel((nx, ny)))
          if i < e['exit_index']:
            continue
        result.add((nx, ny))
  return result


def exit_acceptance(e, following):
  return e['turn_accept'].get(following, e['exit_accept'])


def goal_distance(current,goals):
  return min(distance(current,to_pixel(p)) for p in goals)


def direction_for(key):
  return next(d for d,k in MOVE_DIRECTIONS.items() if k == key)


def local_command(grid,clearance,current,goals,area,speed,blocked):
  start = nearest_open(grid,current)
  if not is_open(grid,to_grid(current)):
    # 가능한 위치로 실제 이동. 통로 주행 중에는 호출하지 않음.
    tx,ty = to_pixel(start)
    dx,dy = tx-current[0],ty-current[1]
    direction = ((1 if dx>0 else -1),0) if abs(dx)>=abs(dy) else (0,(1 if dy>0 else -1))
    return DIRECTIONS[direction],200,direction,None
  allowed = area if area[start[1],start[0]] else None
  p = straight_goal_path(grid,start,goals,current,allowed,blocked)
  if p is None:
    p = grid_search(grid,clearance,start,goals,allowed,blocked)
  if p is None or len(p)<2:
    raise RuntimeError('진입/탈출 영역까지 보조 경로 없음: {}'.format(current))
  key,_,direction = next_command(p,current,INITIAL_SPEED)
  key,ms,direction = next_command(p,current,speed[key])
  return key,ms,direction,p


def room_entry_lane(grid, room, e):
  # 직선 통로의 진입 영역을 방 쪽으로 역투영해 접근 가능한 띠를 만든다.
  if len(e['key']) != 1:
    return set()
  dx, dy = direction_for(e['key'])
  cx, cy = to_grid(room['pixel'])
  back = cx*dx + cy*dy - (room['arrival_radius_px']+9)//CELL_SIZE
  lane = set(e['entry'])
  for x, y in e['entry']:
    while x*dx + y*dy > back:
      x, y = x-dx, y-dy
      if not is_open(grid, (x,y)):
        break
      lane.add((x,y))
  if goal_distance(room['pixel'], lane) > room['arrival_radius_px'] + 9:
    return set()
  return lane


def capture_verified(full_map, grid, capture, before, ms, validate=None, on_failure=None):
  limit = POSITION_MAX_SPEED * ms / 1000.0 + POSITION_MARGIN
  for attempt in range(MAX_POSITION_RETRIES + 1):
    try:
      filename = 'waypoint_current.png' if attempt == 0 else 'waypoint_retry_{}.png'.format(attempt)
      after = capture(full_map, filename)
      if before is not None and distance(after, before) > limit:
        raise ValueError('이동 범위 초과: {} -> {} (허용 {:.1f}px)'.format(before, after, limit))
      nearest_open(grid, after)
      if validate is not None:
        validate(after)
      return after
    except (ValueError, RuntimeError) as exc:
      print('위치 검증 실패 [{}/{}]: {}'.format(attempt + 1, MAX_POSITION_RETRIES + 1, exc))
      if on_failure is not None:
        on_failure(attempt+1, exc, attempt < MAX_POSITION_RETRIES)
  raise RuntimeError('위치 재확인 실패: 추가 이동 없이 중단')


def zone_passed(grid, current, path, goals, index, limit=None):
  # 좌표 하나가 아니라 진행 경로의 단면을 통과했는지 본다.
  cell = to_grid(current)
  if cell in goals:
    return True
  if not is_open(grid, cell):
    snap = nearest_open(grid, current)
    if distance(current, to_pixel(snap)) <= 3.5 and snap in goals:
      return True
    if limit is not None:
      pos, offset = progress(path, current)
      return (index - 2 <= pos <= limit and offset <= MAX_SNAP_PX
              and goal_distance(current, goals) <= MAX_SNAP_PX)
    return False
  pos, offset = progress(path, current)
  return (offset <= 6 and pos >= index and (limit is None or pos <= limit)
          and goal_distance(current, goals) <= 12)


def exit_reached(grid, current, e, exits, following, nodes):
  if to_grid(current) in exit_acceptance(e, following):
    return True
  # 분기점의 특별 탈출 조건은 통과 좌표나 근접 거리로 무시하지 않는다.
  if e.get('turn_key') or following in e['turn_exits']:
    return False
  if zone_passed(grid, current, e['path'], exits, e['exit_index']):
    return True
  # 이미 다음 구간에 진입했다면 이전 출구를 다시 찾아가지 않는다.
  if following is not None and is_open(grid, to_grid(current)):
    nxt = nodes[e['target']]['segments'][following]
    j, off = progress(nxt['path'], current)
    i, prev_off = progress(e['path'], current)
    if j >= 2 and off <= 4.5 and j <= nxt.get('entry_index', len(nxt['path'])-1)+3:
      return i >= e['exit_index']-3 and off+1 < prev_off
  return False


def forward_command(key, current, goals, speed):
  dx, dy = direction_for(key)
  norm = math.hypot(dx, dy)
  ahead = max(((to_pixel(p)[0]-current[0])*dx+(to_pixel(p)[1]-current[1])*dy)/norm for p in goals)
  # 방향 유지. 출구 부근에서만 입력을 짧게 하여 다른 분기로 넘어가지 않게 한다.
  # 예상보다 빠른 캐릭터도 교차로를 지나치지 않도록 가까운 출구에서 감속.
  conservative = max(speed[key], 20.0)
  ms = min(EDGE_MOVE_MS, max(120, int(1000 * max(2, ahead-3) / conservative)))
  return key, ms, (dx, dy), None
