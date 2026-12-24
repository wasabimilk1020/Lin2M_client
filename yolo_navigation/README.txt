공통 YOLO 이동 기능
=================
이 폴더에는 모델 로딩 및 캐시(model_cache.py), 탐지 시간 기록(scan_timing.py),
키보드 이동 중 스캔과 리플레이 중 스캔(pattern_scan.py)만 유지합니다.

던전 전용 이동 코드, 학습 스크립트, 데이터셋 및 가중치는
dungeons/<던전 ID>/ 아래에서 관리합니다.

오만 1층(dungeon_01):
- navigation/: 개별 이동 및 실시간 탐지 테스트
- training/: 학습/검증 스크립트 및 dataset/
- models/: 배포 모델 및 runs/의 기존 버전별 가중치

기존 yolo_navigation.restore_models 등의 명령 대신
python -m dungeons.dungeon_01.training.restore_models --help
형식으로 실행합니다.

전체 디렉터리 구조, 실행/학습 명령, 기존 로컬 학습 파일의 백업 및 이동 방법은
dungeons/README.md를 참고하세요.
