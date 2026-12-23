# -*- coding: utf-8 -*-
"""Replay handoff gates. Grid cells, not exact destination coordinates."""

import math

CORRECTION_MAX_STEPS = 5
CORRECTION_MAX_DISTANCE = 30.0
CORRECTION_MAX_MS = 600

# Candidates reviewed on the static map. Non-wall forks use the common
# junction core or a branch-specific core; do not push through a fork.
# Bounds are inclusive grid indices. J01 uses a separate raw-pixel wall test.
GATES = {
  'J01': {None: (100, 103, 191, 192)},
  'J02': {None: (130, 132, 194, 200), 'R05': (131, 132, 194, 200)},
  'J03': {None: (157, 158, 192, 194), 'R04': (158, 159, 192, 193), 'R02': (157, 158, 193, 195)},
  'J06': {None: (83, 84, 85, 86)},
  'J11': {None: (251, 252, 122, 124), 'R09': (251, 253, 123, 124), 'R11': (250, 252, 121, 123)},
}
J01_WALL_X = (300, 313)
J01_WALL_Y = (567, 573)
J02_R05_X = (394, 397)


def goals(nav, grid, edge, following=None):
  spec = GATES.get(edge['target'])
  if spec is None:
    return nav.exit_goals(grid, {}, edge, following)
  x1, x2, y1, y2 = spec.get(following, spec[None])
  cells = {(x, y) for x in range(x1, x2+1) for y in range(y1, y2+1)
           if nav.is_open(grid, (x, y))}
  if not cells:
    raise RuntimeError('교차로 인계 영역 없음: ' + edge['target'])
  return cells


def reached(nav, grid, edge, current, nodes, following=None):
  target = edge['target']
  if target not in GATES:
    return nav.exit_reached(grid, current, edge, nav.exit_goals(grid, nodes, edge, following), following, nodes)
  cells = goals(nav, grid, edge, following)
  if target == 'J01':
    x, y = current
    if not (J01_WALL_X[0] <= x <= J01_WALL_X[1] and J01_WALL_Y[0] <= y <= J01_WALL_Y[1]):
      return False
    # The map mask is slightly inside the actual wall. Allow observed wall
    # positions only near a genuine open cell, not arbitrary wall pixels.
    try:
      nav.nearest_open(grid, current)
    except RuntimeError:
      return False
    return True
  if target == 'J02' and following == 'R05' and not (J02_R05_X[0] <= current[0] <= J02_R05_X[1]):
    return False
  if nav.to_grid(current) in cells:
    return True
  if target == 'J02':
    return False
  # No blanket 9px expansion into the incoming corridor. A wall-side
  # localization error is accepted only when its nearest cell is in the gate.
  if not nav.is_open(grid, nav.to_grid(current)):
    try:
      snap = nav.nearest_open(grid, current)
    except RuntimeError:
      return False
    return snap in cells and nav.distance(current, nav.to_pixel(snap)) <= 5.0
  # If actually in the intended outgoing branch already, never turn back.
  if following is not None and following in nodes[target]['segments']:
    nxt = nodes[target]['segments'][following]
    j, off = nav.progress(nxt['path'], current)
    i, prev_off = nav.progress(edge['path'], current)
    return (i >= edge['exit_index']-2 and 2 <= j <= min(8, len(nxt['path'])-1)
            and off <= 4.5 and off+1 < prev_off)
  return False


def wall_move(edge, current):
  if edge['target'] == 'J01' and J01_WALL_X[0] <= current[0] <= J01_WALL_X[1] and J01_WALL_Y[1] < current[1] <= 590:
    return 'w', 300 if current[1] <= 581 else 600
  return None


def point(value):
  if not isinstance(value, (list, tuple)) or len(value) != 2 or any(type(x) is not int for x in value):
    raise ValueError('잘못된 지도 좌표: {}'.format(value))
  return tuple(value)


def close_to(a, b, tolerance):
  a, b = point(a), point(b)
  return math.hypot(a[0] - b[0], a[1] - b[1]) <= tolerance


def correct_arrival(nav, grid, clearance, nodes, edge, current, move, capture, log=print, following=None):
  # 녹화 종료 좌표 대신 교차로 인계 영역으로 이동한다.
  exits = goals(nav, grid, edge, following)
  accepted = exits if edge['target'] in GATES else nav.exit_acceptance(edge, following)
  target = edge['target']
  def arrived(p):
    return reached(nav, grid, edge, p, nodes, following)

  if arrived(current):
    log({'event':'arrival_confirmed', 'target':target, 'position':current, 'corrections':0})
    return current
  area = nav.path_area(grid, edge['path'], 5)
  speed = {key:nav.INITIAL_SPEED for key in nav.MOVE_DIRECTIONS.values()}
  blocked = set()
  stagnant = 0
  best = nav.goal_distance(current, accepted)
  for step in range(CORRECTION_MAX_STEPS):
    index, offset = nav.progress(edge['path'], current)
    if (nav.goal_distance(current, accepted) > CORRECTION_MAX_DISTANCE or offset > 15
        or index < max(edge.get('entry_index', 0), edge['exit_index'] - 12)):
      raise RuntimeError('{} 도착 영역에서 크게 벗어남: {}. 자동 보정 중단.'.format(target, current))
    # 첫 보정은 기존 통로 진행 방향을 우선한다. 정체 시 기존 국소 탐색으로 전환한다.
    key = edge.get('turn_keys', {}).get(following, edge.get('turn_key')) if index >= edge['exit_index'] - 5 else None
    key = key or edge.get('key')
    ahead = 0
    if key:
      dx, dy = nav.direction_for(key)
      ahead = max((nav.to_pixel(p)[0]-current[0])*dx + (nav.to_pixel(p)[1]-current[1])*dy for p in exits)
    local = None
    wall = wall_move(edge, current)
    if wall and stagnant == 0:
      key, ms = wall
    elif step == 0 and key and ahead > 3:
      key, ms, direction, local = nav.forward_command(key, current, exits, speed)
    else:
      key, ms, direction, local = nav.local_command(grid, clearance, current, exits, area, speed, blocked)
    ms = min(CORRECTION_MAX_MS, ms)
    log({'event':'arrival_correction', 'target':target, 'step':step+1, 'position':current, 'key':key, 'ms':ms})
    move(key, ms)
    after = capture(current, ms, step+1)
    if arrived(after):
      log({'event':'arrival_confirmed', 'target':target, 'position':after, 'corrections':step+1})
      return after
    dist = nav.goal_distance(after, accepted)
    if dist < best - 0.5:
      best, stagnant = dist, 0
    else:
      stagnant += 1
      if local and len(local) > 1:
        blocked.add((local[0], local[1]))
    if stagnant >= 2 or dist > best + 8:
      raise RuntimeError('{} 도착 보정 정체: {}. 추가 이동 없이 중단.'.format(target, after))
    current = after
  raise RuntimeError('{} 도착 보정 횟수 초과: {}'.format(target, current))


