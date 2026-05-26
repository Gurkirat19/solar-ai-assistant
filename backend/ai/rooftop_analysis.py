import cv2

import numpy as np

def analyze_rooftop(image_path):

    image = cv2.imread(image_path)

    height, width, _ = image.shape

    gray = cv2.cvtColor(
        image,
        cv2.COLOR_BGR2GRAY
    )

    brightness = np.mean(gray)

    roof_area = int((height * width) / 100)

    efficiency = int(
        (brightness / 255) * 100
    )

    panels = max(
        4,
        int(roof_area / 300)
    )

    savings = panels * 12000

    return {

        "roof_area":
            f"{roof_area} sqm",

        "solar_efficiency":
            f"{efficiency}%",

        "recommended_panels":
            str(panels),

        "estimated_savings":
            f"₹{savings}/year",

        "installation_feasibility":
            "High"
    }