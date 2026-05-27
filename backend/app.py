from flask import Flask, request, jsonify
from flask_cors import CORS
import os
import uuid
from ai.rooftop_analysis import analyze_rooftop
from ai.energy_predictor import predict_energy
from ai.weather import get_weather
from ai.yolo_detector import detect_rooftop_objects
from database.db import analysis_collection
from flask_jwt_extended import JWTManager
from auth import auth

os.environ["YOLO_CONFIG_DIR"] = "/tmp/Ultralytics"

app = Flask(__name__)
CORS(app)

app.config["JWT_SECRET_KEY"] = "solar-secret"

jwt = JWTManager(app)

app.register_blueprint(auth)

UPLOAD_FOLDER = "uploads"

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

@app.route("/")
def home():
    return jsonify({
        "message": "Backend Running"
    })

@app.route("/analyze", methods=["POST"])
def analyze():

    try:

        if "image" not in request.files:

            return jsonify({
                "error": "No image uploaded"
            })

        image = request.files["image"]

        filename = f"{uuid.uuid4()}.png"

        filepath = os.path.join(
            UPLOAD_FOLDER,
            filename
        )

        image.save(filepath)

        result = analyze_rooftop(filepath)

        predicted_energy = predict_energy(150)

        result["predicted_energy"] = (
            str(predicted_energy) + " kWh"
        )

        print(result)

        return jsonify(result)

    except Exception as e:

        print(e)

        return jsonify({
            "error": str(e)
        })
    

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False
    )

