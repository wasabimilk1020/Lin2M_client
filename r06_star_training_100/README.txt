R06 YOLO 재학습 패키지 (100 epoch)
================================

원본: Google Drive Lineage2M_utNabMyhwB.mp4 (42.33초, 1280x720).
4fps로 추출한 169개 장면 중 62개의 실제 프레임을 선별했다.
문양이 보이는 프레임 52개, 문양 미노출 프레임 10개.
학습 129장 = 실제 문양 40장 + 실제 배경 9장 + 가림 증강 80장.
검증 13장 = 실제 문양 12장 + 배경 1장.
문양은 기존처럼 작은 별의 중심을 기준으로 주변을 포함하는 320x240 박스.
클래스 ID 1 (r06_star_hub), 클래스 0 (j02_brazier)은 모델 호환용 이름 유지.
label_previews/에서 원본 62장 전체 박스와 중심을 검토할 수 있다.
labels_manifest.csv는 영상 프레임 번호와 추정 시간, 좌표, 분할을 기록한다.
검증 분할은 시간 블록 단위로 구성했고, 증강한 이미지는 train에만 저장했다.

실행 (Windows)
--------------
ZIP 전체를 Lineage2M_client 저장소 루트에 압축 해제.
r06_star_training_100 폴더와 yolo_navigation 폴더가 같은 위치에 있는지 확인.
기존 YOLO 실행에 사용하던 Python 환경에서 저장소 루트로 이동 후:

  python .\r06_star_training_100\train_r06.py --device 0 --epochs 100

CPU를 사용하려면 --device cpu. GPU 메모리가 부족하면 --batch 2.
기존 yolo_navigation/route_landmarks.pt에서 시작한다.
이전 학습과 같은 imgsz=640, batch=4, freeze=10, optimizer=AdamW, lr0=.002,
mosaic=0, translate=.16, scale=.16, hsv_v=.35, fliplr=0, amp=False.
patience=0으로 조기 종료 비활성화. 중단/오류가 없으면 100 epoch 실행.
결과: r06_star_training_100/runs/fit/weights/best.pt 및 last.pt
재실행하면 fit2 등 별도 폴더이므로 콘솔의 최종 경로 확인.
기존 배포 파일은 덮어쓰지 않는다.

검증
----
test_failures/는 20261222_100647_687617 디버그의 최신 실패 원본 4장이다.
학습 또는 검증 데이터에 들어가지 않는다.
test_previous/는 이전 검증용 이미지(있을 경우)로, 함께 비교할 수 있다.

  python .\r06_star_training_100\check_r06.py .\r06_star_training_100\runs\fit\weights\best.pt
  python .\r06_star_training_100\check_r06.py .\r06_star_training_100\runs\fit\weights\last.pt
  python .\r06_star_training_100\check_r06.py .\yolo_navigation\r06_star_wide.pt

check_r06.py는 R06 클래스의 최대 신뢰도, 0.4 이상 탐지 수,
런타임 박스 유효성(단일 박스, 화면 끝 3px 이상), 표시된 이미지를 제공한다.
런타임 박스 유효성은 중앙 도착 판정과 동일하지 않다.
checks/에서 예측 중심이 실제 문양 중심인지 반드시 확인한다.
단일 영상에서 선별했으므로 서로 다른 캐릭터/환경에 대한 일반화는 추가 검증 필요.
기존 J02용 모델(route_landmarks.pt)은 바꾸지 말 것.
좋은 성능이 확인된 새 가중치만 r06_star_wide.pt 교체 후보로 사용.
