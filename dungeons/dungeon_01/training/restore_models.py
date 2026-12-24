import argparse
import hashlib
import shutil
from pathlib import Path
from ..paths import ROOT, RUNS

EXPECTED = {
  'floor_pattern_v3': '48052af9d6daed01484c0b06ccb2ad6abcec9a95',
  'corridor_entrance_v5': '38a3b9df56fa70c0a031896b95b4cec9d78a1c53',
}


def git_blob_sha(path):
  data = path.read_bytes()
  return hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()


def main():
  base = Path(__file__).resolve().parent
  parser = argparse.ArgumentParser()
  parser.add_argument('--backup', type=Path, default=ROOT / 'yolo_navigation_backup')
  args = parser.parse_args()
  sources = {}
  for name, expected in EXPECTED.items():
    source = args.backup / 'runs' / name / 'weights' / 'best.pt'
    if not source.is_file():
      raise FileNotFoundError(source)
    sha = git_blob_sha(source)
    if sha != expected:
      print(f'주의: {name}의 로컬 가중치가 GitHub와 다릅니다. 로컬 가중치를 유지합니다. ({sha})')
    dest = RUNS / name / 'weights' / 'best.pt'
    if dest.exists() and git_blob_sha(dest) != sha:
      raise FileExistsError(f'다른 가중치가 이미 존재합니다: {dest}')
    sources[name] = (source, dest, sha)
  for name, (source, dest, sha) in sources.items():
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
      shutil.copy2(source, dest)
    if git_blob_sha(dest) != sha:
      raise RuntimeError(f'복사 검증 실패: {dest}')
    csv = source.parent.parent / 'results.csv'
    if csv.is_file() and not (dest.parent.parent / 'results.csv').exists():
      shutil.copy2(csv, dest.parent.parent / 'results.csv')
    print(f'복사 및 검증 완료: {dest}')
  # Optional pretrained model, if previously downloaded inside the old folder.
  source = args.backup / 'yolo26n.pt'
  if source.is_file() and not (ROOT / source.name).exists():
    shutil.copy2(source, ROOT / source.name)
  print('기존 백업 폴더는 자동 삭제하지 않습니다.')


if __name__ == '__main__':
  main()
