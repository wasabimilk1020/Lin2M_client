yolo_navigation 정리본
======================
최종 문양 v3, 계단 v5, 새 통로 기둥 v1만 유지합니다.
Segmentation, 이전 버전 데이터/모델, 이전 모델 비교 스크립트는 제외했습니다.

[교체 방법 - 반드시 기존 모델 보존]
1. 실행 중인 YOLO 테스트/학습을 종료합니다.
2. 기존 프로젝트 루트에서 yolo_navigation 폴더를 yolo_navigation_backup으로 이름 변경합니다.
   (동일 이름의 백업이 이미 있으면 다른 이름으로 백업하고 아래 --backup 경로를 지정하세요.)
3. ZIP을 프로젝트 루트에 풀어 새 yolo_navigation 폴더를 만듭니다.
   waypoint_navigation 폴더는 변경하지 않습니다.
4. 프로젝트 루트에서 실행:
   python -m yolo_navigation.restore_models
   이 명령은 백업에서 문양 v3, 계단 v5 best.pt를 복사하고 원본/복사본 해시를 비교합니다.
   선택적으로 results.csv와 기존 기본 모델 yolo26n.pt도 복사합니다.
   가중치 원본은 ZIP에 들어 있지 않습니다. 반드시 기존 폴더를 보존하세요.
   백업 경로가 다른 경우: python -m yolo_navigation.restore_models --backup "경로"
5. 두 기존 실시간 테스트로 모델 작동을 확인한 뒤 백업 삭제 여부를 결정합니다.
   python -m yolo_navigation.yolo_live_test
   python -m yolo_navigation.yolo_corridor_v5_live_test

[새 기둥 학습]
python -m yolo_navigation.train_pillar_v1 --batch 4
python -m yolo_navigation.yolo_pillar_live_test
GPU 0, imgsz=512, epochs=60, conf=0.25, SCAN_INTERVAL=0.2.
기존 계단 v5의 중복 탐지 제거를 유지했습니다.
초록색: 기둥 박스. 노란색 BASE: 박스 하단 중앙(받침대 위치 근사).
F12: 종료. 이 테스트는 이동 명령을 보내지 않습니다.
양쪽 기둥은 pillar 한 클래스로 학습합니다. 철창, 나선형 기둥, 일반 벽은 대상이 아닙니다.
기둥의 상단이 화면 밖으로 나간 경우 보이는 부분을 라벨링했습니다.
영상 프레임을 수동 라벨링한 초기 데이터로, 가려진 장면과 좌우 기둥 구별은 실제 테스트로 검증해야 합니다.
별도 영상 corridor.mp4를 검증 세트로 사용했습니다.

[재학습용]
python -m yolo_navigation.train_floor_v3 --batch 4
python -m yolo_navigation.train_corridor_v5 --batch 4
이미 모델을 복원한 경우에는 실행할 필요가 없습니다.
재학습 코드는 기존 runs 폴더 덮어쓰기를 방지합니다.
문양 v3 재학습의 기본 초기 가중치는 yolo26n.pt로 변경했습니다(이전 v2 가중치 제거 때문).
필요하면 --weights "기존 v2 best.pt 경로"로 이전 학습 방식에 맞출 수 있습니다.
기존 최종 가중치를 복사해 쓰면 모델 자체는 달라지지 않습니다.
학습/Windows 실행은 이 환경에서 검증하지 않았습니다.
