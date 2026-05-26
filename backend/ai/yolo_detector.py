from ultralytics import YOLO

model = YOLO("yolov8n.pt")

def detect_rooftop_objects(image_path):

    results = model(image_path)

    detections = []

    for result in results:

        boxes = result.boxes

        for box in boxes:

            detections.append({
                "class": int(box.cls[0]),
                "confidence": float(box.conf[0])
            })

    return detections