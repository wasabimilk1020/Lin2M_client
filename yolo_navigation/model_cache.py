# -*- coding: utf-8 -*-
"""Reuse warmed YOLO models for sequential navigation in one client process."""
from functools import lru_cache
from pathlib import Path
from time import perf_counter


def load_model(path, device=0):
  return _load_model(Path(path).resolve(), device)


@lru_cache(maxsize=None)
def _load_model(path, device):
  import numpy as np
  from ultralytics import YOLO

  if not path.is_file():
    raise FileNotFoundError(path)
  started = perf_counter()
  model = YOLO(str(path))
  model.predict(source=np.zeros((720, 1280, 3), dtype=np.uint8),
                imgsz=512, conf=.25, device=device, verbose=False)
  print(f'[YOLO] MODEL READY {path} | device={device} | {perf_counter()-started:.2f}s', flush=True)
  return model
