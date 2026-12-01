import os

from flask import Flask, jsonify, request
from flask_cors import CORS
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash

from auth import auth_bp, json_error, role_required, token_required
from models import TASK_STATUSES, Project, Task, User, db


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-secret-change-me-in-production-0123456789"),
        SQLALCHEMY_DATABASE_URI="sqlite:///app.db",  # -> backend/instance/app.db
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        TOKEN_EXPIRY_MINUTES=30,
        ADMIN_USERNAME=os.environ.get("ADMIN_USERNAME", "admin"),
        ADMIN_PASSWORD=os.environ.get("ADMIN_PASSWORD", "Admin12345!"),
    )
    if config:
        app.config.update(config)

    CORS(app, resources={r"/api/*": {"origins": "*"}})
    db.init_app(app)
    app.register_blueprint(auth_bp)
    register_routes(app)
    register_error_handlers(app)

    with app.app_context():
        db.create_all()
        seed_admin(app)
    return app


def seed_admin(app):
    """Create the first admin account if none exists (credentials from env/config)."""
    if User.query.filter_by(role="admin").first() is None:
        db.session.add(
            User(
                username=app.config["ADMIN_USERNAME"],
                password_hash=generate_password_hash(app.config["ADMIN_PASSWORD"]),
                role="admin",
            )
        )
        db.session.commit()

def get_json_object():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


def clean_text(data, key, max_len, required):
    """Returns (value, error). Missing optional keys return (None, None)."""
    if key not in data:
        return (None, f"{key} is required") if required else (None, None)
    value = data[key]
    if not isinstance(value, str):
        return None, f"{key} must be text"
    value = value.strip()
    if required and not value:
        return None, f"{key} cannot be empty"
    if len(value) > max_len:
        return None, f"{key} must be at most {max_len} characters"
    return value, None


def owned_or_error(model, item_id, user):
    """Fetch a record; users may only touch their own, admins may touch any."""
    item = db.session.get(model, item_id)
    if item is None:
        return None, json_error(f"{model.__name__} not found", 404)
    if user.role != "admin" and item.user_id != user.id:
        return None, json_error("You do not have permission to access this record", 403)
    return item, None


def username_map():
    return {u.id: u.username for u in User.query.all()}

def register_routes(app):
    @app.get("/api/health")
    def health():
        return jsonify(status="ok"), 200

    @app.get("/api/projects")
    @token_required
    def list_projects(current_user):
        query = Project.query if current_user.role == "admin" else Project.query.filter_by(user_id=current_user.id)
        owners = username_map()
        projects = query.order_by(Project.id).all()
        return jsonify(projects=[p.to_dict(owners.get(p.user_id)) for p in projects]), 200

    @app.post("/api/projects")
    @token_required
    def create_project(current_user):
        data = get_json_object()
        if data is None:
            return json_error("Request body must be a JSON object", 400)
        name, err = clean_text(data, "name", 100, required=True)
        if err:
            return json_error(err, 400)
        description, err = clean_text(data, "description", 500, required=False)
        if err:
            return json_error(err, 400)

        project = Project(name=name, description=description or "", user_id=current_user.id)
        db.session.add(project)
        db.session.commit()
        return jsonify(project=project.to_dict(current_user.username)), 201

    @app.get("/api/projects/<int:project_id>")
    @token_required
    def get_project(current_user, project_id):
        project, err = owned_or_error(Project, project_id, current_user)
        if err:
            return err
        return jsonify(project=project.to_dict(username_map().get(project.user_id))), 200

    @app.put("/api/projects/<int:project_id>")
    @token_required
    def update_project(current_user, project_id):
        project, err = owned_or_error(Project, project_id, current_user)
        if err:
            return err
        data = get_json_object()
        if data is None:
            return json_error("Request body must be a JSON object", 400)
        name, err = clean_text(data, "name", 100, required=False)
        if err:
            return json_error(err, 400)
        if "name" in data and not name:
            return json_error("name cannot be empty", 400)
        description, err = clean_text(data, "description", 500, required=False)
        if err:
            return json_error(err, 400)

        if name is not None:
            project.name = name
        if description is not None:
            project.description = description
        db.session.commit()
        return jsonify(project=project.to_dict(username_map().get(project.user_id))), 200

    @app.delete("/api/projects/<int:project_id>")
    @token_required
    def delete_project(current_user, project_id):
        project, err = owned_or_error(Project, project_id, current_user)
        if err:
            return err
        for task in Task.query.filter_by(project_id=project.id).all():  # cascade
            db.session.delete(task)
        db.session.delete(project)
        db.session.commit()
        return jsonify(message="Project deleted"), 200

    @app.get("/api/tasks")
    @token_required
    def list_tasks(current_user):
        query = Task.query if current_user.role == "admin" else Task.query.filter_by(user_id=current_user.id)
        project_id = request.args.get("project_id", type=int)
        if project_id is not None:
            query = query.filter_by(project_id=project_id)
        return jsonify(tasks=[t.to_dict() for t in query.order_by(Task.id).all()]), 200

    @app.post("/api/tasks")
    @token_required
    def create_task(current_user):
        data = get_json_object()
        if data is None:
            return json_error("Request body must be a JSON object", 400)
        title, err = clean_text(data, "title", 150, required=True)
        if err:
            return json_error(err, 400)
        status = data.get("status", "todo")
        if status not in TASK_STATUSES:
            return json_error(f"status must be one of: {', '.join(TASK_STATUSES)}", 400)
        project_id = data.get("project_id")
        if not isinstance(project_id, int) or isinstance(project_id, bool):
            return json_error("project_id is required and must be a number", 400)

        project, err = owned_or_error(Project, project_id, current_user)
        if err:
            return err
        task = Task(title=title, status=status, project_id=project.id, user_id=project.user_id)
        db.session.add(task)
        db.session.commit()
        return jsonify(task=task.to_dict()), 201

    @app.get("/api/tasks/<int:task_id>")
    @token_required
    def get_task(current_user, task_id):
        task, err = owned_or_error(Task, task_id, current_user)
        if err:
            return err
        return jsonify(task=task.to_dict()), 200

    @app.put("/api/tasks/<int:task_id>")
    @token_required
    def update_task(current_user, task_id):
        task, err = owned_or_error(Task, task_id, current_user)
        if err:
            return err
        data = get_json_object()
        if data is None:
            return json_error("Request body must be a JSON object", 400)
        title, err = clean_text(data, "title", 150, required=False)
        if err:
            return json_error(err, 400)
        if "title" in data and not title:
            return json_error("title cannot be empty", 400)
        if "status" in data and data["status"] not in TASK_STATUSES:
            return json_error(f"status must be one of: {', '.join(TASK_STATUSES)}", 400)

        if title is not None:
            task.title = title
        if "status" in data:
            task.status = data["status"]
        db.session.commit()
        return jsonify(task=task.to_dict()), 200

    @app.delete("/api/tasks/<int:task_id>")
    @token_required
    def delete_task(current_user, task_id):
        task, err = owned_or_error(Task, task_id, current_user)
        if err:
            return err
        db.session.delete(task)
        db.session.commit()
        return jsonify(message="Task deleted"), 200

    @app.get("/api/admin/users")
    @token_required
    @role_required("admin")
    def admin_users(current_user):
        counts = {}
        for p in Project.query.all():
            counts[p.user_id] = counts.get(p.user_id, 0) + 1
        users = [{**u.to_dict(), "project_count": counts.get(u.id, 0)} for u in User.query.order_by(User.id).all()]
        return jsonify(users=users), 200

    @app.get("/api/admin/stats")
    @token_required
    @role_required("admin")
    def admin_stats(current_user):
        return jsonify(
            total_users=User.query.count(),
            admin_count=User.query.filter_by(role="admin").count(),
            total_projects=Project.query.count(),
            total_tasks=Task.query.count(),
            tasks_done=Task.query.filter_by(status="done").count(),
        ), 200


def register_error_handlers(app):
    @app.errorhandler(HTTPException)
    def handle_http_error(e):
        return json_error(e.description or e.name, e.code)

    @app.errorhandler(Exception)
    def handle_unexpected(e):
        app.logger.exception("Unhandled error")
        return json_error("Internal server error", 500)


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
