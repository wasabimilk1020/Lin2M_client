"""Run the currently deployed or trained R06 model against held-out failure screenshots."""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument('weights', type=Path)
  parser.add_argument('--device', default='cpu')
  args = parser.parse_args()
  from ultralytics import YOLO
  from PIL import Image, ImageDraw

  weights = args.weights.resolve()
  model = YOLO(str(weights))
  if [model.names[i] for i in range(len(model.names))] != ['j02_brazier', 'r06_star_hub']:
    raise ValueError('Unexpected model classes')
  dest = ROOT / 'checks' / (weights.parent.parent.name + '_' + weights.stem)
  dest.mkdir(parents=True, exist_ok=True)
  for folder in ('test_failures', 'test_previous'):
    print(f'[{folder}]')
    for f in sorted((ROOT / folder).glob('*')):
      if f.suffix.lower() not in ('.png', '.jpg', '.jpeg'):
        continue
      im = Image.open(f).convert('RGB')
      if im.size != (1280,720):
        print(f'{f.name}: skipped, unexpected size {im.size}')
        continue
      rows = model.predict(str(f), device=args.device, imgsz=640, conf=.001,
                           classes=[1], verbose=False)[0].boxes.data.cpu().tolist()
      accepted = [r for r in rows if r[4] >= .4]
      best = max((r[4] for r in rows), default=0.)
      valid = len(accepted) == 1 and min(accepted[0][0], accepted[0][1], 1280-accepted[0][2], 720-accepted[0][3]) >= 3
      print(f'{f.name}: max_conf={best:.3f}, detections_at_0.4={len(accepted)}, runtime_box_valid={valid}')
      d = ImageDraw.Draw(im)
      for x1,y1,x2,y2,score,_ in (accepted or rows[:1]):
        col = 'cyan' if score >= .4 else 'yellow'
        d.rectangle((x1,y1,x2,y2),outline=col,width=3)
        cx,cy=(x1+x2)/2,(y1+y2)/2
        d.line((cx-15,cy,cx+15,cy),fill=col,width=3)
        d.line((cx,cy-15,cx,cy+15),fill=col,width=3)
        d.text((x1,max(0,y1-18)),f'{score:.3f}',fill=col)
      im.save(dest / f'{folder}_{f.stem}.jpg',quality=95)
  print('Preview:',dest)
  print('A valid box is not an arrival verdict; verify the hub center visually.')


if __name__ == '__main__':
  main()
