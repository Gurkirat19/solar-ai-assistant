from flask import Blueprint, request, jsonify

from flask_jwt_extended import (
    create_access_token
)

from database.db import users_collection

import bcrypt

auth = Blueprint("auth", __name__)


@auth.route("/signup", methods=["POST"])
def signup():

    data = request.json

    email = data["email"]

    password = data["password"]

    existing = users_collection.find_one({
        "email": email
    })

    if existing:

        return jsonify({
            "error": "User already exists"
        })

    hashed = bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt()
    )

    users_collection.insert_one({
        "email": email,
        "password": hashed
    })

    return jsonify({
        "message": "Signup successful"
    })


@auth.route("/login", methods=["POST"])
def login():

    data = request.json

    email = data["email"]

    password = data["password"]

    user = users_collection.find_one({
        "email": email
    })

    if not user:

        return jsonify({
            "error": "User not found"
        })

    if not bcrypt.checkpw(
        password.encode("utf-8"),
        user["password"]
    ):

        return jsonify({
            "error": "Invalid password"
        })

    token = create_access_token(
        identity=email
    )

    return jsonify({
        "token": token,
        "email": email
    })