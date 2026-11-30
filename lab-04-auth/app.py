import os
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY", "dev-only-secret-change-me-in-production-0123456789"
)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///auth.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
TOKEN_EXPIRY_MINUTES = 30
JWT_ALGORITHM = "HS256"
VALID_ROLES = {"admin", "user"}

db = SQLAlchemy(app)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)  # salted hash only
    role = db.Column(db.String(20), nullable=False, default="user")

    def to_dict(self):
        # Never include password_hash in API output.
        return {"id": self.id, "username": self.username, "role": self.role}


with app.app_context():
    db.create_all()

def create_token(user):
    now = datetime.now(timezone.utc)
    payload = {
        "user_id": user.id,
        "role": user.role,
        "iat": now,
        "exp": now + timedelta(minutes=TOKEN_EXPIRY_MINUTES),
    }
    return jwt.encode(payload, app.config["SECRET_KEY"], algorithm=JWT_ALGORITHM)


def token_required(f):

    @wraps(f)
    def decorated(*args, **kwargs):
        parts = request.headers.get("Authorization", "").split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return jsonify(error="Missing or malformed Authorization header"), 401

        try:
            payload = jwt.decode(
                parts[1],
                app.config["SECRET_KEY"],
                algorithms=[JWT_ALGORITHM],  # pin the algorithm
                options={"require": ["exp", "user_id"]},
            )
        except jwt.ExpiredSignatureError:
            return jsonify(error="Token has expired"), 401
        except jwt.InvalidTokenError:
            return jsonify(error="Invalid token"), 401

        current_user = db.session.get(User, payload["user_id"])
        if current_user is None:
            return jsonify(error="User no longer exists"), 401

        return f(current_user, *args, **kwargs)

    return decorated


def role_required(role):

    def wrapper(f):
        @wraps(f)
        def decorated(current_user, *args, **kwargs):
            if current_user.role != role:
                return jsonify(error=f"Requires '{role}' role"), 403
            return f(current_user, *args, **kwargs)

        return decorated

    return wrapper


@app.post("/api/auth/register")
def register():
    data = request.get_json(silent=True) or {}
    username = data.get("username")
    password = data.get("password")
    role = data.get("role", "user")

    if not isinstance(username, str) or not 3 <= len(username.strip()) <= 80:
        return jsonify(error="username must be 3-80 characters"), 400
    if not isinstance(password, str) or len(password) < 8:
        return jsonify(error="password must be at least 8 characters"), 400
    if role not in VALID_ROLES:
        return jsonify(error="role must be 'admin' or 'user'"), 400

    username = username.strip()
    if User.query.filter_by(username=username).first():
        return jsonify(error="Username already exists"), 409

    user = User(
        username=username,
        password_hash=generate_password_hash(password),  # salted hash
        role=role,
    )
    db.session.add(user)
    db.session.commit()
    return jsonify(message="User registered", user=user.to_dict()), 201


@app.post("/api/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    username = data.get("username")
    password = data.get("password")

    if not isinstance(username, str) or not isinstance(password, str):
        return jsonify(error="username and password are required"), 400

    user = User.query.filter_by(username=username.strip()).first()
    if user is None or not check_password_hash(user.password_hash, password):
        return jsonify(error="Invalid username or password"), 401

    return jsonify(
        token=create_token(user),
        token_type="Bearer",
        expires_in=TOKEN_EXPIRY_MINUTES * 60,
    ), 200


@app.get("/api/auth/profile")
@token_required
def profile(current_user):
    return jsonify(user=current_user.to_dict()), 200


@app.get("/api/admin/system-stats")
@token_required
@role_required("admin")
def system_stats(current_user):
    return jsonify(
        total_users=User.query.count(),
        admin_count=User.query.filter_by(role="admin").count(),
        user_count=User.query.filter_by(role="user").count(),
        requested_by=current_user.username,
    ), 200


if __name__ == "__main__":
    app.run(debug=True)
