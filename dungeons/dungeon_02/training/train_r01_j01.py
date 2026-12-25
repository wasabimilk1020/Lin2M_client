"""Train the labeled dungeon_02 R01 -> J01 landmarks."""
import argparse
from pathlib import Path

DUNGEON = Path(__file__).resolve().parents[1]
DATASET = DUNGEON/'training'/'dataset'/'r01_j01_dataset'
RUNS = DUNGEON/'models'/'runs'


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument('--device',default='0')
  parser.add_argument('--epochs',type=int,default=100)
  parser.add_argument('--batch',type=int,default=8)
  parser.add_argument('--base',default='yolo26n.pt')
  parser.add_argument('--dataset',type=Path,default=DATASET)
  args = parser.parse_args()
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
      val='images/val',names={0:'lane_stripe',1:'triangle',2:'junction_right'}),
      sort_keys=False),encoding='utf-8')
  from ultralytics import YOLO
  YOLO(args.base).train(data=str(config),device=args.device,epochs=args.epochs,
                        batch=args.batch,imgsz=512,project=str(RUNS),name='r01_j01',
                        exist_ok=True,fliplr=0.,flipud=0.,degrees=0.,mosaic=0.,
                        translate=.06,scale=.15)
  print(RUNS/'r01_j01'/'weights'/'best.pt')


if __name__ == '__main__':
  main()
