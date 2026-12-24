# 던전별 이동 코드 및 데이터

현재 오만 1층은 `dungeon_01`이다. 각 던전의 이동 코드, 학습 자료, 모델, 지도는 해당 던전 폴더에서 관리한다.

```text
Lin2M_client/
  yolo_navigation/                   # 공통 YOLO 모델 캐시, 탐지 시간, 이동 중 스캔
  waypoint_navigation/               # 공통 지도 위치 인식, 경로 탐색, 입력, 오버레이, 실행 진입점
  dungeons/
    dungeon_01/
      navigation/                    # 구간별 이동, 도착 판정, SIFT, 리플레이 연결
      training/
        dataset/                     # 학습 이미지, 라벨, 분할 및 학습 설정
        train_*.py                   # 던전 01 학습 스크립트
        check_*.py                   # 학습 모델 검증
      models/                        # 배포 가중치 및 현재 사용 중인 버전별 모델
        runs/                        # 기존 YOLO 학습 결과 (weights/best.pt 등)
      maps/                          # 전체 지도, 마스크, 그리드, 웨이포인트, 이동 설정
      recordings/                    # 기존 리플레이 및 녹화 (던전 01에서 사용)
      refs/                          # 기존 SIFT용 참조 자료 (던전 01에서 사용)
      tests/                         # 던전 01 단위 테스트
  debug/
    dungeon_01/                      # 통합 이동 디버그 (48시간 자동 정리)
```

## 실행 및 신규 던전 추가

`button_func.py`의 `oman_info`에서 던전 ID를 지정하면 기존 `live(dungeon_id=..., goal=...)` 호출이 해당 던전의 실행 모듈을 선택한다.
기존 기본값은 `dungeon_01`이며 클라이언트의 초기화 호출과 실행 명령은 바뀌지 않았다.

```powershell
python -m waypoint_navigation.waypoint_click_route --dungeon dungeon_01 --goal R06
```

신규 던전의 경우 해당 ID 폴더 아래 `maps/`, `models/`, `navigation/`, `training/`을 추가하고,
`navigation/waypoint_click_route.py`에 동일한 진입점 `live(show_overlay=True, use_candidates=True, goal=None, dungeon_id=...)`,
`initialize_navigation(device=0, dungeon_id=...)`를 구현한다. 모듈은 던전 ID로 자동 선택되며, 이동 코드가 없으면 다른 던전의 코드를 실행하지 않고 오류를 발생시킨다.
신규 던전에서는 SIFT용 refs와 리플레이 recordings는 필수하지 않다.
공통 지도 엔진은 R01을 시작점으로 사용하는 지도 규격을 공유한다. 신규 지도에 R06 출구 정보가 없어도 된다. 출구 정보가 필요하면 `room_exit_targets`에 방별로 지정할 수 있다.
던전 실행 시작 시 `dungeon_paths.select_dungeon(dungeon_id)`로 데이터 경로를 선택하고, 던전 변경 시 공통 지도 캐시(`nav.load_cached_data.cache_clear()`)와 자체 참조 캐시를 초기화한다. 기존 던전 01 코드는 이 절차를 유지한다.
추가 던전은 실제 지도와 이동 로직을 제작하고 검증한 뒤 버튼과 연결한다.

## 학습 및 개별 실행 명령

저장소 루트에서 `python -m` 형식으로 실행한다. 예:

```powershell
python -m dungeons.dungeon_01.training.train_floor_v9 --device 0
python -m dungeons.dungeon_01.training.train_obstacle_v4 --device 0
python -m dungeons.dungeon_01.training.train_r19 --help
python -m dungeons.dungeon_01.training.train_r19_exit --help
python -m dungeons.dungeon_01.training.train_r06_star --help
python -m dungeons.dungeon_01.navigation.yolo_r01_j03 --device 0
python -m dungeons.dungeon_01.navigation.r01_floor_test
python -m waypoint_navigation.route_recorder
python -m unittest discover -s tests
python -m unittest discover -s dungeons/dungeon_01/tests -t .
```

이전 `yolo_navigation.train_*` 및 개별 이동 모듈의 실행 경로는 위와 같은 던전별 모듈 경로로 변경되었다.
기존 학습 가중치와 결과 기록은 `models/runs/`에서 동일한 버전/파일명으로 유지한다. 기존 `args.yaml`은 과거 학습 기록으로 보존한다.
학습 전 로컬 설정 YAML은 새 데이터 경로를 기준으로 다시 생성된다. R19 영상 입력은 기존처럼 저장소 루트나 다운로드 폴더 등에서 찾는다.
새 R19 및 R06/랜드마크 학습의 임시 데이터와 결과는 `training/` 안에 생성된다.

Git으로 관리되는 파일은 pull 시 새 위치에 반영된다. Git에서 무시되는 로컬 `last.pt`, 학습 결과, 추가 영상, 자체 학습 데이터 등은 자동 이동되지 않는다.
필요한 경우 기존 `yolo_navigation/dataset/` → `dungeons/dungeon_01/training/dataset/`, `yolo_navigation/runs/` → `dungeons/dungeon_01/models/runs/`에 필요한 파일만 백업 후 복사한다(이미 있는 모델/데이터를 덮어쓰지 않도록 주의).
기존 `r19_training/`, `r19_exit_training/` 등 로컬 학습 결과도 자동 삭제하지 않는다.

## 이전 학습 자료 복구

`landmarks_ipigp5lz`(J02/R06 초기 랜드마크 학습)와 `r06_star_training_100`(R06 100 epoch 학습) 폴더는 실행 저장소에서 정리했다. 두 폴더의 best.pt는 현재 `dungeon_01/models/route_landmarks.pt` 및 `dungeon_01/models/r06_star_wide.pt`와 각각 동일하다. 재학습을 위해 이미지, 라벨, 스크립트, 가중치가 필요한 경우 Git 이력에서 복구할 수 있다.

저장소 루트에서 실행한다.

```bash
git restore --source=3937b23251df503d8cf263bb2c6ee841d777efa9 --worktree -- landmarks_ipigp5lz r06_star_training_100
```

복구된 학습 폴더와 새로 생성되는 `landmarks_*` 폴더는 Git에서 무시한다.
R06 재학습 스크립트를 사용할 때는 현재 모델 경로를 명시한다.

```bash
python r06_star_training_100/train_r06.py --base dungeons/dungeon_01/models/route_landmarks.pt --device 0 --epochs 100
```
