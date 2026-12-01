# Task Tracker: Flask REST API + Vanilla JS Frontend

A decoupled web application. A JWT-authenticated **Flask + SQLite** REST API serves a
**vanilla HTML/CSS/JavaScript** single-page frontend that is previewed with the
VS Code **Live Preview** extension.

Users register, log in, and manage **Projects** that contain **Tasks**. Standard users
see and change only their own records; admins can see and change everything.

## Architecture

```mermaid
flowchart LR
    subgraph Browser["Browser (Live Preview, port 3000)"]
        UI["index.html + styles.css + app.js"]
        LS[("localStorage<br/>JWT")]
    end
    subgraph API["Flask API (port 5000)"]
        CORS["Flask-CORS"]
        AUTH["auth.py<br/>@token_required<br/>@role_required"]
        ROUTES["app.py<br/>routes + validation<br/>JSON error handlers"]
        MODELS["models.py<br/>SQLAlchemy models"]
    end
    DB[("SQLite<br/>instance/app.db")]

    UI <-->|read / write token| LS
    UI -->|"fetch() + Authorization: Bearer JWT"| CORS
    CORS --> AUTH --> ROUTES --> MODELS --> DB
```

### Data model

```mermaid
erDiagram
    USER ||--o{ PROJECT : owns
    PROJECT ||--o{ TASK : contains
    USER ||--o{ TASK : "owns (via project)"
    USER {
        int id PK
        string username UK
        string password_hash "salted hash, never plain text"
        string role "user | admin"
        datetime created_at
    }
    PROJECT {
        int id PK
        string name
        string description
        int user_id FK
        datetime created_at
    }
    TASK {
        int id PK
        string title
        string status "todo | in_progress | done"
        int project_id FK
        int user_id FK "same as the project owner"
        datetime created_at
    }
```

### Request flow

1. `POST /api/auth/login` verifies the password with `check_password_hash` and returns a signed JWT
   (`user_id`, `role`, `iat`, `exp`; HS256, 30-minute expiry).
2. The frontend stores the token in `localStorage` and sends `Authorization: Bearer <token>` on every call.
3. `@token_required` verifies the signature and expiry (expired or invalid tokens return `401`) and
   injects the current user into the route.
4. `@role_required("admin")` guards admin routes (`403` for standard users). The role is read from the
   **database**, not from the token, so a forged `role` claim grants nothing.
5. Ownership checks: standard users get `403` when they touch another user's project or task. Admins pass.

## Project layout

```
final-project/
├── backend/
│   ├── app.py              # app factory, CRUD routes, admin routes, JSON error handlers, admin seeding
│   ├── auth.py             # register/login/profile, JWT helpers, @token_required, @role_required
│   ├── models.py           # User, Project, Task
│   ├── requirements.txt
│   └── instance/app.db     # created automatically on first run (git-ignored)
├── frontend/
│   ├── index.html
│   ├── styles.css
│   └── app.js              # fetch() + async/await, token handling, DOM updates, toasts
├── thunder-collection_final.json
└── README.md
```

## Setup

### 1. Backend

```bash
cd final-project/backend
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py                      # API on http://127.0.0.1:5000
```

The database and tables are created on first start. An **admin account is seeded** if none exists:

| Username | Password      |
|----------|---------------|
| `admin`  | `Admin12345!` |

Override these (and set a real secret) with environment variables before starting:

```bash
export SECRET_KEY="a-long-random-string"
export ADMIN_USERNAME="myadmin"
export ADMIN_PASSWORD="a-strong-password"
```

Public registration always creates standard `user` accounts; the `role` field in a register request is ignored.

To reset all data, stop the server and delete `backend/instance/app.db`.

### 2. Frontend (VS Code Live Preview)

1. Install the **Live Preview** extension (publisher: Microsoft) in VS Code.
2. Right-click `frontend/index.html` and choose **Show Preview** (or **Open with Live Server** for an external browser).
   It is served from `http://127.0.0.1:3000`.
3. Keep the backend running. The frontend calls `http://127.0.0.1:5000/api`, which is set by `API_BASE` at the top of `app.js`.

### 3. Using the app

- **Register** a new account (auto-logs you in) or **log in** as `admin`.
- Create projects, add tasks, change task status from the dropdown, edit or delete with the buttons.
  Everything updates in place without a page reload.
- The admin account sees every user's projects (labelled with the owner) and an **Admin overview** panel.
- **Log out** clears the stored token. Expired or invalid tokens send you back to the login screen with a message.

## API reference

Base URL: `http://127.0.0.1:5000`. Protected routes need `Authorization: Bearer <token>`.
All errors use one shape: `{"error": "message"}`.

### Public

| Method | Path           | Description  | Success |
|--------|----------------|--------------|---------|
| GET    | `/api/health`  | Health check | 200     |

### Authentication

| Method | Path                 | Auth   | Body                                    | Success | Errors             |
|--------|----------------------|--------|-----------------------------------------|---------|--------------------|
| POST   | `/api/auth/register` | none   | `{"username", "password"}`              | 201     | 400 invalid, 409 username taken |
| POST   | `/api/auth/login`    | none   | `{"username", "password"}`              | 200 `{token, token_type, expires_in, user}` | 400, 401 |
| GET    | `/api/auth/profile`  | user   |                                         | 200 `{user}` | 401           |

Rules: username 3-30 characters (`A-Z a-z 0-9 . _ -`), password at least 8 characters.

### Projects

| Method | Path                       | Auth        | Body                        | Success | Errors             |
|--------|----------------------------|-------------|-----------------------------|---------|--------------------|
| GET    | `/api/projects`            | user, admin | (users: own, admin: all)    | 200 `{projects}` | 401       |
| POST   | `/api/projects`            | user, admin | `{"name", "description?"}`  | 201 `{project}`  | 400, 401  |
| GET    | `/api/projects/<id>`       | owner, admin|                             | 200 `{project}`  | 401, 403, 404 |
| PUT    | `/api/projects/<id>`       | owner, admin| `{"name?", "description?"}` | 200 `{project}`  | 400, 401, 403, 404 |
| DELETE | `/api/projects/<id>`       | owner, admin|                             | 200 (also deletes its tasks) | 401, 403, 404 |

### Tasks

| Method | Path                    | Auth        | Body                                          | Success | Errors             |
|--------|-------------------------|-------------|-----------------------------------------------|---------|--------------------|
| GET    | `/api/tasks`            | user, admin | optional `?project_id=`                       | 200 `{tasks}` | 401          |
| POST   | `/api/tasks`            | owner of the project, admin | `{"title", "project_id", "status?"}` | 201 `{task}` | 400, 401, 403, 404 |
| GET    | `/api/tasks/<id>`       | owner, admin|                                               | 200 `{task}`  | 401, 403, 404 |
| PUT    | `/api/tasks/<id>`       | owner, admin| `{"title?", "status?"}`                       | 200 `{task}`  | 400, 401, 403, 404 |
| DELETE | `/api/tasks/<id>`       | owner, admin|                                               | 200           | 401, 403, 404 |

`status` is one of `todo`, `in_progress`, `done` (default `todo`).

### Admin only (`role == "admin"`, otherwise 403)

| Method | Path                | Description                                   |
|--------|---------------------|-----------------------------------------------|
| GET    | `/api/admin/users`  | All users with their project counts           |
| GET    | `/api/admin/stats`  | Totals for users, admins, projects, tasks     |

### Example

```bash
# log in
curl -s -X POST http://127.0.0.1:5000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"Admin12345!"}'

# use the token
curl -s http://127.0.0.1:5000/api/projects -H "Authorization: Bearer <token>"
```

## Testing with Thunder Client

`thunder-collection_final.json` contains 37 requests: public, auth (including 401/409/400 cases),
project and task CRUD, ownership checks (`403`), admin-only routes (`200` vs `403`), and cleanup.

1. Start the backend on a **fresh database** (delete `backend/instance/app.db` first). The collection registers fixed usernames, so re-running on an old database returns `409`.
2. In Thunder Client: **Collections > Import** and select `thunder-collection_final.json`.
3. Create and select an environment (**Env > New Environment**), for example `Final`. The login requests save `userToken`, `otherToken` and `adminToken`, and the create requests save `projectId` and `taskId`.
4. Run the requests in order (right-click the collection and choose **Run All**). Every request has status-code checks.

## Security notes

- Passwords are hashed with Werkzeug's `generate_password_hash` (salted); plain text is never stored or returned.
- JWTs are signed (HS256), carry an `exp`, and are decoded with the algorithm pinned, so `alg=none` and wrong-key tokens are rejected.
- The login error message is the same for an unknown user and a wrong password.
- The frontend renders all user content with `textContent`, so stored text cannot inject HTML.
- `SECRET_KEY` and the seeded admin password have development defaults. Set the environment variables above for anything beyond local use.
- The token is kept in `localStorage` as the assignment specifies. That is convenient for a class project, but a production app would prefer an `HttpOnly` cookie.
