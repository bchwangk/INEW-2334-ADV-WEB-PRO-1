import re
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import Blueprint, current_app, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from models import User, db

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")


def json_error(message, status, **extra):
    return jsonify({"error": message, **extra}), status


def create_token(user):
    now = datetime.now(timezone.utc)
    payload = {
        "user_id": user.id,
        "role": user.role,
        "iat": now,
        "exp": now + timedelta(minutes=current_app.config["TOKEN_EXPIRY_MINUTES"]),
    }
    return jwt.encode(payload, current_app.config["SECRET_KEY"], algorithm="HS256")


def token_required(f):

    @wraps(f)
    def decorated(*args, **kwargs):
        parts = request.headers.get("Authorization", "").split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return json_error("Missing or malformed Authorization header", 401)
        try:
            payload = jwt.decode(
                parts[1],
                current_app.config["SECRET_KEY"],
                algorithms=["HS256"],  # pin the algorithm
                options={"require": ["exp", "user_id"]},
            )
        except jwt.ExpiredSignatureError:
            return json_error("Token has expired. Please log in again.", 401)
        except jwt.InvalidTokenError:
            return json_error("Invalid token", 401)

        current_user = db.session.get(User, payload["user_id"])
        if current_user is None:
            return json_error("User no longer exists", 401)
        return f(current_user, *args, **kwargs)

    return decorated


def role_required(role):

    def wrapper(f):
        @wraps(f)
        def decorated(current_user, *args, **kwargs):
            if current_user.role != role:
                return json_error(f"Requires '{role}' role", 403)
            return f(current_user, *args, **kwargs)

        return decorated

    return wrapper


@auth_bp.post("/register")
def register():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return json_error("Request body must be a JSON object", 400)
    username = data.get("username")
    password = data.get("password")

    if not isinstance(username, str) or not USERNAME_RE.match(username.strip()):
        return json_error("Username must be 3-30 characters: letters, numbers, . _ -", 400)
    if not isinstance(password, str) or len(password) < 8:
        return json_error("Password must be at least 8 characters", 400)

    username = username.strip()
    if User.query.filter_by(username=username).first():
        return json_error("Username already taken", 409)


    user = User(username=username, password_hash=generate_password_hash(password), role="user")
    db.session.add(user)
    db.session.commit()
    return jsonify(message="Registered successfully", user=user.to_dict()), 201


@auth_bp.post("/login")
def login():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return json_error("Request body must be a JSON object", 400)
    username = data.get("username")
    password = data.get("password")
    if not isinstance(username, str) or not isinstance(password, str):
        return json_error("Username and password are required", 400)

    user = User.query.filter_by(username=username.strip()).first()
    if user is None or not check_password_hash(user.password_hash, password):
        return json_error("Invalid username or password", 401)

    return jsonify(
        token=create_token(user),
        token_type="Bearer",
        expires_in=current_app.config["TOKEN_EXPIRY_MINUTES"] * 60,
        user=user.to_dict(),
    ), 200


@auth_bp.get("/profile")
@token_required
def profile(current_user):
    return jsonify(user=current_user.to_dict()), 200
