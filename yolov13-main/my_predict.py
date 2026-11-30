import sys
# 优先读取当前项目文件夹里面的ultralytics，不用conda的官方库
sys.path.insert(0, ".")

from ultralytics import YOLO

model = YOLO("./yolov13n.pt")
res = model.predict(source="./example/images", save=True)
print("推理结束，结果在 runs/detect/predict")
