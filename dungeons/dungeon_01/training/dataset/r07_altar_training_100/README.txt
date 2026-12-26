R07 altar-only YOLO detection dataset
Source: R07.mp4, original 1280x720.
Class 0: r07_altar. Tight bounds on the visible rock mound; the tall wall, torch and broad platform floor are excluded. Partially visible recognizable mounds are included.
Training images are sampled from the approach / first movement (0.5 s grid), and validation from the last movement block plus one background frame. Since both splits come from one video, measure real-world generalization using a separate recording.
No torch labels or weights included. This is a standalone altar model, not a replacement for the torch model.
Windows Command Prompt, from within this folder:
yolo detect train model=yolo26n.pt data="%CD%\data.yaml" epochs=100 imgsz=640 batch=8 device=0 workers=0 fliplr=0.0 mosaic=0.0 project=runs name=fit
