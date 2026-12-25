"""Train the labeled dungeon_02 J01 -> R03 landmarks and pillar footprints."""
import argparse
from pathlib import Path

DUNGEON = Path(__file__).resolve().parents[1]
DATASET = DUNGEON/'training'/'dataset'/'j01_r03_dataset'
RUNS = DUNGEON/'models'/'runs'


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument('--device',default='0')
  parser.add_argument('--epochs',type=int,default=100)
  parser.add_argument('--batch',type=int,default=8)
  parser.add_argument('--base',default='yolo26n.pt')
  parser.add_argument('--dataset',type=Path,default=DATASET)
  parser.add_argument('--name',default='j01_r03')
  args = parser.parse_args()
  if (RUNS/args.name).exists():
    raise FileExistsError(f'학습 결과 폴더가 이미 존재합니다. --name으로 새 이름을 지정하세요: {RUNS/args.name}')
  dataset = args.dataset.resolve()
  for split in ('train','val'):
    images = set(p.stem for p in (dataset/'images'/split).glob('*.jpg'))
    labels = set(p.stem for p in (dataset/'labels'/split).glob('*.txt'))
    if not images or images != labels:
      raise ValueError(f'학습 자료 누락: {dataset} ({split})')
  # Absolute path avoids Ultralytics resolving path: . against its global datasets_dir.
  config = dataset/'data_local.yaml'
  import yaml
  config.write_text(yaml.safe_dump(dict(path=str(dataset),train='images/train',
      val='images/val',names={0:'diamond_ornament',1:'left_corner_triangle',2:'large_ornament',3:'pillar_body',4:'pillar_base'}),
      sort_keys=False),encoding='utf-8')
  from ultralytics import YOLO
  YOLO(args.base).train(data=str(config),device=args.device,epochs=args.epochs,
                        batch=args.batch,imgsz=512,project=str(RUNS),name=args.name,
                        exist_ok=False,fliplr=0.,flipud=0.,degrees=0.,mosaic=0.,
                        translate=.06,scale=.15)
  print(RUNS/args.name/'weights'/'best.pt')


if __name__ == '__main__':
  main()
