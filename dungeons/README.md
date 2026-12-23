# 던전별 데이터

현재 오만 1층은 `dungeon_01`이며 경로는 `waypoint_navigation/dungeon_paths.py`에서 관리한다.
`button_func.py`의 `oman_info`에서 던전 ID를 지정하면 `live(dungeon_id=..., goal=...)`에 전달된다.
기존 호출은 던전 ID를 생략하면 `dungeon_01`을 사용한다.

- maps/ — 전체 지도, 마스크, 그리드, 웨이포인트, 이동 설정, R01 보정 좌표
- recordings/ — 구간별 녹화와 백업. 새 녹화도 이곳에 저장한다.
- refs/ — junction_visual_refs, route_floor_refs 문양 참조 자료
- models/ — 횃불, 별 문양, 화로 탐지용 배포 가중치

다음 던전은 같은 구조의 별도 폴더에 준비하고 `oman_info`에 등록한다.
각 이동 실행 시작 시 던전 ID를 선택하고, 이전 던전의 지도·녹화·SIFT 및 랜드마크 캐시는 던전 변경 시 초기화한다.
직접 실행할 때는 `python -m waypoint_navigation.waypoint_click_route --dungeon dungeon_01 --goal R06` 형식으로 지정한다.
현재 공통 이동 로직에는 오만 1층의 구간·판정 좌표가 남아 있으므로 새 던전의 실제 적용 및 검증은 별도로 필요하다.
학습용 dataset과 runs 및 runs에서 직접 읽는 모델은 yolo_navigation에 유지한다.
PC별로 Git에 없는 추가 녹화나 참조 파일은 기존 폴더에 남으므로 새 경로로 별도 복사한다.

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
