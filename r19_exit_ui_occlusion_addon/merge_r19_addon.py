"""Merge the new video labels; keep two debug sessions in a dedicated test split."""
from pathlib import Path
import argparse
import shutil
import yaml

NAMES = ['purple_rock', 'stone_pillar', 'torch']

def merge(dataset):
  addon = Path(__file__).resolve().parent
  dataset = dataset.resolve()
  original = dataset / 'data.yaml'
  if not original.is_file():
    raise FileNotFoundError(f'Existing dataset is missing: {original}')
  data = yaml.safe_load(original.read_text(encoding='utf-8-sig'))
  names = data.get('names')
  if isinstance(names, dict):
    names = [names.get(i, names.get(str(i))) for i in range(3)]
  if names != NAMES:
    raise ValueError(f'Class mismatch: {names!r}; expected {NAMES!r}')
  for split in ('train', 'val'):
    for kind in ('images', 'labels'):
      if not (dataset/kind/split).is_dir():
        raise FileNotFoundError(dataset/kind/split)
  plan = []
  for split in ('train', 'val', 'test'):
    dest_split = 'r19_ui_test' if split == 'test' else split
    images = {p.stem:p for p in (addon/'images'/split).glob('*.jpg')}
    labels = {p.stem:p for p in (addon/'labels'/split).glob('*.txt')}
    if images.keys() != labels.keys():
      raise ValueError(f'Image/label mismatch: {split}')
    for kind,files in (('images',images),('labels',labels)):
      dest = dataset/kind/dest_split
      if split == 'test' and dest.exists():
        extra = {p.name for p in dest.iterdir() if p.is_file()} - {p.name for p in files.values()}
        if extra:
          raise ValueError(f'Unexpected files in dedicated test directory: {sorted(extra)}')
      for path in files.values():
        target = dest/path.name
        if target.exists() and target.read_bytes() != path.read_bytes():
          raise FileExistsError(f'Refusing to overwrite different file: {target}')
        plan.append((path,target))
  config = dataset/'data_r19_ui.yaml'
  updated = dict(data)
  updated.update(path=dataset.as_posix(), train='images/train', val='images/val',
                 test='images/r19_ui_test', names=NAMES)
  updated.pop('yaml_file',None)
  for source,target in plan:
    target.parent.mkdir(parents=True,exist_ok=True)
    if not target.exists():
      shutil.copyfile(source,target)
  config.write_text(yaml.safe_dump(updated,sort_keys=False,allow_unicode=True),encoding='utf-8')
  print('Merged:',len(plan)//2,'image/label pairs')
  print('Original data.yaml unchanged. Test files isolated.')
  print('Dataset config:',config)

if __name__ == '__main__':
  parser = argparse.ArgumentParser()
  parser.add_argument('--dataset',type=Path,required=True)
  merge(parser.parse_args().dataset)
