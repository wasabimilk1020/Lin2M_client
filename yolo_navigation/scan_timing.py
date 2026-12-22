"""Capture and YOLO scan timing in milliseconds, excluding debug output."""
import time


def predict(model, timing=None, *, started=None, **kwargs):
  if timing is None:
    return model.predict(**kwargs)[0]
  started = time.monotonic() if started is None else started
  result = model.predict(**kwargs)[0]
  timing['predict_seconds'] = timing.get('predict_seconds', 0.) + (time.monotonic()-started)
  # Ultralytics reports the model forward pass separately from predict().
  inference = (getattr(result, 'speed', None) or {}).get('inference')
  previous = timing.get('model_inference_ms', 0.)
  timing['model_inference_ms'] = (previous + float(inference)
                                  if previous is not None and inference is not None else None)
  return result


def scan_times(started, captured, finished, timing):
  # inference_ms covers predict() and any lazy model setup; model_inference_ms is only forward.
  capture = (captured-started)*1000
  inference = timing.get('predict_seconds', 0.)*1000
  total = (finished-started)*1000
  model_inference = timing.get('model_inference_ms')
  return {
    'capture_ms': round(capture, 1),
    'inference_ms': round(inference, 1),
    'postprocess_ms': round(max(0., total-capture-inference), 1),
    'total_ms': round(total, 1),
    'model_inference_ms': round(model_inference, 1) if model_inference is not None else None,
  }
