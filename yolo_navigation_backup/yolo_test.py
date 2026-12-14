from ultralytics import YOLO

model = YOLO("yolo26n.pt")

for i in range(10):
  model.predict(
    source="bus.jpg",
    device=0,
    show=False
  )