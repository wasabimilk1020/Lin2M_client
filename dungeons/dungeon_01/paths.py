from pathlib import Path

DUNGEON_DIR = Path(__file__).resolve().parent
ROOT = DUNGEON_DIR.parents[1]
MODELS = DUNGEON_DIR / 'models'
TRAINING = DUNGEON_DIR / 'training'
DATASET = TRAINING / 'dataset'
RUNS = MODELS / 'runs'
