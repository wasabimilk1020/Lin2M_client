# 던전별 데이터

현재 던전은 dungeon_01이며 경로는 waypoint_navigation/dungeon_paths.py에서 관리한다.

- maps/ — 전체 지도, 마스크, 그리드, 웨이포인트, 이동 설정, R01 보정 좌표
- recordings/ — 구간별 녹화와 백업. 새 녹화도 이곳에 저장한다.
- refs/ — junction_visual_refs, route_floor_refs 문양 참조 자료
- models/ — 횃불, 별 문양, 화로 탐지용 배포 가중치

다음 던전은 같은 구조의 별도 폴더에 준비한다. 실행 중 던전 전환은 아직 지원하지 않는다.
구간별 동작과 판정값은 기존 코드에 남아 있으므로 새 던전 적용 전에 확인한다.
학습용 dataset과 runs 및 runs에서 직접 읽는 모델은 yolo_navigation에 유지한다.
PC별로 Git에 없는 추가 녹화나 참조 파일은 기존 폴더에 남으므로 새 경로로 별도 복사한다.
