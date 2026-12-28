# R19 → R21 돌기둥 UI 가림 추가 학습 데이터

기존 Lin2M_client main의 dungeons/dungeon_01/training/train_r19_exit.py 기준 클래스 및 이미지 형태를 유지한다.

- 0 = purple_rock (보라색 돌무더기)
- 1 = stone_pillar (돌기둥)
- 2 = torch (횃불)

## 데이터 구성

| split | 출처 | 이미지 | 돌무더기 | 돌기둥 | 횃불 |
|---|---|---:|---:|---:|---:|
| train | Lineage2M_K2WdUf86pZ.mp4, 9.4–20.4초 | 48 | 74 | 62 | 4 |
| val | 같은 영상의 앞 구간 1.6–5.2초 | 7 | 10 | 11 | 0 |
| test | 20261228_111301_720245/r19_r21, 7장 + 20261228_095652_262166/r19_r21, 6장 | 13 | 12 | 16 | 0 |

원본 영상은 1280×720, 30fps. 영상 샘플은 기존 학습 코드와 동일한 640×360으로 변환하였다. 테스트 13장은 원본 캡처 1280×720 JPG 그대로 사용하였다. 모든 라벨 좌표는 YOLO 정규화 xywh 형식이다. UI가 겹친 부분은 식별 가능한 전체 객체 윤곽으로 라벨링했다. 완전히 가려졌거나 식별 불가능한 화면 경계의 작은 조각은 라벨링하지 않았다. 추가 합성 증강은 하지 않았다.

실패 로그 둘 다 R21 돌무더기+돌기둥 정렬 중 미검출. 테스트에는 성공 검출된 프레임과 기존 모델에서 실패한 프레임을 함께 넣었다. test는 train/val에 포함하지 않는다. 단, 각 디버그의 연속 프레임은 상관성이 높으므로 독립적인 13개 장면을 의미하지는 않는다. 횃불은 test에 없으므로 해당 클래스를 테스트 평가하는 용도로는 적합하지 않다.

manifest.csv: 원본과 프레임 번호/시퀀스, 클래스 개수, 이미지 해시.
label_preview.jpg: 학습 및 실패 시험 이미지 6장의 라벨 확인용(자홍=돌무더기, 노랑=돌기둥).
data.yaml: 추가 데이터만 별도로 사용할 경우의 설정. 기존 모델 능력 유지 목적이면 기존 데이터에 합쳐서 학습하는 것을 추천.

## 기존 데이터에 합치기 (PowerShell)

ZIP을 저장소 루트에 풀어 r19_exit_ui_occlusion_addon 폴더가 보이도록 한다.
기존 학습 데이터가 train_r19_exit.py의 기본 위치에 생성되어 있다는 전제이다.

```powershell
$addon = (Resolve-Path ".\r19_exit_ui_occlusion_addon").Path
$base = (Resolve-Path ".\dungeons\dungeon_01\training\r19_exit_training\dataset").Path
python "$addon\merge_r19_addon.py" --dataset "$base"
$data = "$base\data_r19_ui.yaml"
$model = (Resolve-Path ".\dungeons\dungeon_01\models\r19_exit.pt").Path
$project = (Resolve-Path ".\dungeons\dungeon_01\training\r19_exit_training").Path + "\runs"
```

merge_r19_addon.py는 클래스 순서와 기존 학습/검증 폴더를 확인한 뒤 복사한다. 동일 파일은 재복사하지 않고, 이름만 같고 내용이 다른 파일은 덮어쓰지 않는다. 기존 data.yaml은 변경하지 않는다. 새 data_r19_ui.yaml을 생성하며, debug 시험 데이터는 images/r19_ui_test, labels/r19_ui_test로 복사된다. 기존 학습 데이터가 다른 위치라면 $base만 실제 경로로 바꾼다.

### 기존 모델 기준선 평가 (선택)

```powershell
yolo detect val model="$model" data="$data" split=test imgsz=640 batch=8 workers=0 device=0
```

### 기존 모델로 추가 학습

```powershell
yolo detect train model="$model" data="$data" epochs=100 imgsz=640 batch=8 device=0 workers=0 fliplr=0.0 mosaic=0.0 scale=0.0 translate=0.0 project="$project" name=fit_20261228_ui
```

실제 UI 위치가 중요한 샘플이므로 좌우 반전, 모자이크, 이동, 스케일 증강은 사용하지 않는 설정을 제안한다. epochs/batch 등은 환경에 맞춰 변경 가능하다.

### 새 모델 테스트 (학습 완료 후)

```powershell
$best = "$project\fit_20261228_ui\weights\best.pt"
yolo detect val model="$best" data="$data" split=test imgsz=640 batch=8 workers=0 device=0
```

동일 이름으로 반복 학습했다면 Ultralytics가 생성한 실제 실행 폴더 경로를 $best에 지정한다. 시험 결과, 특히 기존 미검출 프레임에서 stone_pillar 임계값(실제 런타임 설정)을 넘기는지와 위치가 맞는지를 확인한 후 새 모델을 배포한다. 이 ZIP 작성 과정에서는 모델 학습, 모델 평가 추론, 저장소 수정/push를 실행하지 않았다.
