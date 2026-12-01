from __future__ import annotations

import csv
import hashlib
import hmac
import html
import io
import json
import os
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Match

ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("FIXIT_DATABASE", ROOT / "data" / "fixit-campus.sqlite3"))
UPLOAD_DIR = Path(os.environ.get("FIXIT_UPLOAD_DIR", ROOT / "data" / "uploads"))
SESSION_COOKIE = "fixit_session"
SESSION_HOURS = 12
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
PASSWORD_ITERATIONS = 310_000
ROLES = {"student", "agent", "admin"}
STATUSES = {
    "NOUVEAU", "A_VALIDER", "ASSIGNE", "EN_COURS", "EN_ATTENTE",
    "RESOLU", "CLOTURE", "REJETE",
}
PRIORITIES = {"faible", "normale", "elevee", "urgente"}
TRANSITIONS = {
    "NOUVEAU": {"A_VALIDER", "ASSIGNE", "REJETE"},
    "A_VALIDER": {"ASSIGNE", "EN_COURS", "REJETE"},
    "ASSIGNE": {"EN_COURS", "EN_ATTENTE", "REJETE"},
    "EN_COURS": {"EN_ATTENTE", "RESOLU"},
    "EN_ATTENTE": {"EN_COURS", "RESOLU", "REJETE"},
    "RESOLU": {"CLOTURE", "EN_COURS"},
    "CLOTURE": set(),
    "REJETE": set(),
}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ALLOWED_FILES = {
    ".jpg": ("image/jpeg", b"\xff\xd8\xff"),
    ".jpeg": ("image/jpeg", b"\xff\xd8\xff"),
    ".png": ("image/png", b"\x89PNG\r\n\x1a\n"),
    ".webp": ("image/webp", b"RIFF"),
    ".pdf": ("application/pdf", b"%PDF-"),
}

app = FastAPI(title="FixIt Campus", version="1.0.0")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
ERROR_PAGES_DIR = ROOT / "error_pages"


class HeadAsGetMiddleware:
    """Applique HEAD aux routes GET tout en supprimant le corps de réponse."""

    def __init__(self, application):
        self.application = application

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.application(scope, receive, send)
            return

        if scope["method"] == "OPTIONS":
            allowed: set[str] = set()
            matched_path = False
            for route in app.router.routes:
                match, _child_scope = route.matches(scope)
                if match is not Match.NONE:
                    matched_path = True
                    methods = getattr(route, "methods", None)
                    allowed.update(methods or ())
                    if not methods and match is Match.FULL:
                        allowed.update({"GET", "HEAD"})
            if matched_path:
                if "GET" in allowed:
                    allowed.add("HEAD")
                allowed.add("OPTIONS")
                method_order = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
                allow_header = ", ".join(method for method in method_order if method in allowed)
                await send({
                    "type": "http.response.start",
                    "status": 204,
                    "headers": [(b"allow", allow_header.encode("ascii"))],
                })
                await send({"type": "http.response.body", "body": b""})
                return
            await self.application(scope, receive, send)
            return

        if scope["method"] != "HEAD":
            await self.application(scope, receive, send)
            return

        head_scope = dict(scope)
        head_scope["method"] = "GET"

        async def send_head_response(message):
            if message["type"] == "http.response.body":
                message = {**message, "body": b""}
            await send(message)

        await self.application(head_scope, receive, send_head_response)


app.add_middleware(HeadAsGetMiddleware)


def error_page_response(status_code: int, detail: object, headers: dict | None = None) -> HTMLResponse:
    try:
        status_text = HTTPStatus(status_code).phrase
    except ValueError:
        status_text = "Erreur HTTP"
    page_path = ERROR_PAGES_DIR / f"{status_code}.html"
    if not page_path.is_file():
        page_path = ERROR_PAGES_DIR / "default.html"
    if page_path.is_file():
        content = page_path.read_text(encoding="utf-8")
    else:
        content = (
            "<!doctype html><html lang='fr'><meta charset='utf-8'>"
            "<title>{{status_code}} {{status_text}}</title>"
            "<h1>{{status_code}} — {{status_text}}</h1><p>{{message}}</p></html>"
        )
    content = (content.replace("{{status_code}}", str(status_code))
               .replace("{{status_text}}", html.escape(status_text))
               .replace("{{message}}", html.escape(str(detail))))
    return HTMLResponse(content, status_code=status_code, headers=headers)


@app.exception_handler(StarletteHTTPException)
async def custom_http_exception_handler(request: Request, exc: StarletteHTTPException):
    if request.url.path == "/api" or request.url.path.startswith("/api/"):
        detail = exc.detail if isinstance(exc.detail, (str, int, float, list, dict, type(None))) else str(exc.detail)
        return JSONResponse({"detail": detail}, status_code=exc.status_code, headers=exc.headers)
    return error_page_response(exc.status_code, exc.detail, exc.headers)


@app.exception_handler(Exception)
async def custom_unhandled_exception_handler(request: Request, _exc: Exception):
    if request.url.path == "/api" or request.url.path.startswith("/api/"):
        return JSONResponse({"detail": "Internal Server Error"}, status_code=500)
    return error_page_response(500, "Une erreur inattendue est survenue.")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    class ClosingConnection(sqlite3.Connection):
        def __exit__(self, exc_type, exc_value, traceback):
            try:
                return super().__exit__(exc_type, exc_value, traceback)
            finally:
                self.close()

    db = sqlite3.connect(DB_PATH, timeout=10, factory=ClosingConnection)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db() -> None:
    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                first_name TEXT NOT NULL,
                last_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'student',
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                csrf_token TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS departments (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                description TEXT NOT NULL DEFAULT '',
                department_id INTEGER REFERENCES departments(id)
            );
            CREATE TABLE IF NOT EXISTS buildings (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                campus TEXT NOT NULL DEFAULT 'Campus principal'
            );
            CREATE TABLE IF NOT EXISTS locations (
                id INTEGER PRIMARY KEY,
                building_id INTEGER NOT NULL REFERENCES buildings(id),
                name TEXT NOT NULL,
                UNIQUE(building_id, name)
            );
            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY,
                ticket_number TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                category_id INTEGER NOT NULL REFERENCES categories(id),
                building_id INTEGER NOT NULL REFERENCES buildings(id),
                location_id INTEGER NOT NULL REFERENCES locations(id),
                requester_id INTEGER NOT NULL REFERENCES users(id),
                assignee_id INTEGER REFERENCES users(id),
                priority TEXT NOT NULL DEFAULT 'normale',
                status TEXT NOT NULL DEFAULT 'NOUVEAU',
                recurring INTEGER NOT NULL DEFAULT 0,
                resolution_note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ticket_comments (
                id INTEGER PRIMARY KEY,
                ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
                author_id INTEGER NOT NULL REFERENCES users(id),
                body TEXT NOT NULL,
                is_internal INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ticket_attachments (
                id INTEGER PRIMARY KEY,
                ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
                uploader_id INTEGER NOT NULL REFERENCES users(id),
                original_name TEXT NOT NULL,
                stored_name TEXT NOT NULL,
                content_type TEXT NOT NULL,
                size INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ticket_status_history (
                id INTEGER PRIMARY KEY,
                ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
                actor_id INTEGER NOT NULL REFERENCES users(id),
                old_status TEXT,
                new_status TEXT NOT NULL,
                reason TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                ticket_id INTEGER REFERENCES tickets(id) ON DELETE CASCADE,
                message TEXT NOT NULL,
                is_read INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY,
                actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                action TEXT NOT NULL,
                object_type TEXT NOT NULL,
                object_id TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_tickets_requester ON tickets(requester_id);
            CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status);
            CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, is_read);
            """
        )
        db.execute("INSERT OR IGNORE INTO departments(name) VALUES ('Services techniques')")
        department_id = db.execute(
            "SELECT id FROM departments WHERE name = 'Services techniques'"
        ).fetchone()["id"]
        for name, description in (
            ("Électricité et éclairage", "Éclairage, prises et alimentation électrique"),
            ("Réseau / Wi-Fi", "Connexion Internet et réseau du campus"),
            ("Informatique et matériel", "Ordinateurs et équipements informatiques"),
            ("Plomberie", "Fuites et équipements sanitaires"),
            ("Climatisation et ventilation", "Température et ventilation"),
            ("Mobilier", "Bureaux, chaises et mobilier"),
            ("Propreté", "Nettoyage et gestion des déchets"),
            ("Accès et portes", "Portes, serrures et accès"),
            ("Sécurité des locaux", "Problèmes de sécurité des locaux"),
            ("Autre", "Autres incidents d'infrastructure"),
        ):
            db.execute(
                "INSERT OR IGNORE INTO categories(name, description, department_id) VALUES (?, ?, ?)",
                (name, description, department_id),
            )
        db.execute(
            "INSERT OR IGNORE INTO buildings(name) VALUES ('Batiment principal')"
        )
        building_id = db.execute(
            "SELECT id FROM buildings WHERE name = 'Batiment principal'"
        ).fetchone()["id"]
        for location in ("Rez-de-chaussee", "Etage 1", "Etage 2", "Bibliotheque", "Laboratoire"):
            db.execute(
                "INSERT OR IGNORE INTO locations(building_id, name) VALUES (?, ?)",
                (building_id, location),
            )
        email = os.environ.get("FIXIT_BOOTSTRAP_ADMIN_EMAIL", "").strip()
        password = os.environ.get("FIXIT_BOOTSTRAP_ADMIN_PASSWORD", "")
        if email and password and EMAIL_RE.fullmatch(email) and len(password) >= 12:
            db.execute(
                """INSERT OR IGNORE INTO users
                   (first_name, last_name, email, password_hash, role, created_at)
                   VALUES ('Admin', 'Campus', ?, ?, 'admin', ?)""",
                (email, hash_password(password), now()),
            )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_ITERATIONS)
    return f"{salt.hex()}:{digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split(":", 1)
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), PASSWORD_ITERATIONS
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def public_user(user: sqlite3.Row | dict) -> dict:
    return {
        "id": user["id"],
        "first_name": user["first_name"],
        "last_name": user["last_name"],
        "email": user["email"],
        "role": user["role"],
        "is_active": bool(user["is_active"]),
    }


def record_audit(db: sqlite3.Connection, actor_id: int | None, action: str,
                 object_type: str, object_id: str, details: str = "") -> None:
    db.execute(
        """INSERT INTO audit_logs(actor_id, action, object_type, object_id, details, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (actor_id, action, object_type, str(object_id), details, now()),
    )


def notify(db: sqlite3.Connection, user_id: int | None, ticket_id: int,
           message: str) -> None:
    if user_id is not None:
        db.execute(
            "INSERT INTO notifications(user_id, ticket_id, message, created_at) VALUES (?, ?, ?, ?)",
            (user_id, ticket_id, message, now()),
        )


def get_current_user(request: Request) -> dict:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(401, "Connexion requise.")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with connect() as db:
        row = db.execute(
            """SELECT u.*, s.csrf_token FROM sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash = ? AND s.expires_at > ?""",
            (token_hash, now()),
        ).fetchone()
    if not row:
        raise HTTPException(401, "Session invalide ou expiree.")
    if not row["is_active"]:
        raise HTTPException(403, "Ce compte est desactive.")
    result = dict(row)
    result["csrf_token"] = row["csrf_token"]
    return result


def require_csrf(request: Request, user: dict = Depends(get_current_user)) -> dict:
    supplied = request.headers.get("X-CSRF-Token", "")
    if not supplied or not hmac.compare_digest(supplied, user["csrf_token"]):
        raise HTTPException(403, "Jeton CSRF manquant ou invalide.")
    return user


def require_roles(*roles: str):
    def dependency(user: dict = Depends(require_csrf)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(403, "Vous n'avez pas les droits necessaires.")
        return user
    return dependency


def get_ticket_or_404(db: sqlite3.Connection, ticket_id: int) -> sqlite3.Row:
    ticket = db.execute(
        """SELECT t.*, c.name AS category, b.name AS building, l.name AS location,
                  u.first_name AS requester_first_name, u.last_name AS requester_last_name,
                  a.first_name AS assignee_first_name, a.last_name AS assignee_last_name
           FROM tickets t JOIN categories c ON c.id=t.category_id
           JOIN buildings b ON b.id=t.building_id JOIN locations l ON l.id=t.location_id
           JOIN users u ON u.id=t.requester_id LEFT JOIN users a ON a.id=t.assignee_id
           WHERE t.id=?""",
        (ticket_id,),
    ).fetchone()
    if not ticket:
        raise HTTPException(404, "Signalement introuvable.")
    return ticket


def ensure_ticket_access(ticket: sqlite3.Row, user: dict) -> None:
    if user["role"] == "student" and ticket["requester_id"] != user["id"]:
        raise HTTPException(403, "Ce signalement ne vous appartient pas.")


def ticket_dict(db: sqlite3.Connection, ticket: sqlite3.Row, user: dict) -> dict:
    comments = db.execute(
        """SELECT c.id, c.body, c.is_internal, c.created_at, u.id AS author_id,
                  u.first_name, u.last_name, u.role
           FROM ticket_comments c JOIN users u ON u.id=c.author_id
           WHERE c.ticket_id=? AND (?=0 OR c.is_internal=0) ORDER BY c.created_at, c.id""",
        (ticket["id"], int(user["role"] == "student")),
    ).fetchall()
    attachments = db.execute(
        """SELECT id, original_name, content_type, size, created_at
           FROM ticket_attachments WHERE ticket_id=? ORDER BY id""",
        (ticket["id"],),
    ).fetchall()
    history = db.execute(
        """SELECT h.old_status, h.new_status, h.reason, h.created_at,
                  u.first_name, u.last_name
           FROM ticket_status_history h JOIN users u ON u.id=h.actor_id
           WHERE h.ticket_id=? ORDER BY h.created_at, h.id""",
        (ticket["id"],),
    ).fetchall()
    data = dict(ticket)
    data["recurring"] = bool(data["recurring"])
    data["requester"] = {
        "id": data.pop("requester_id"),
        "first_name": data.pop("requester_first_name"),
        "last_name": data.pop("requester_last_name"),
    }
    data["assignee"] = (
        {"id": data["assignee_id"], "first_name": data["assignee_first_name"],
         "last_name": data["assignee_last_name"]}
        if data["assignee_id"] else None
    )
    data.pop("assignee_first_name")
    data.pop("assignee_last_name")
    data["comments"] = [dict(row) for row in comments]
    data["attachments"] = [
        {**dict(row), "url": f"/api/tickets/{ticket['id']}/attachments/{row['id']}/download"}
        for row in attachments
    ]
    data["history"] = [dict(row) for row in history]
    return data


def validate_ticket_location(db: sqlite3.Connection, category_id: int,
                             building_id: int, location_id: int) -> None:
    if not db.execute("SELECT id FROM categories WHERE id=?", (category_id,)).fetchone():
        raise HTTPException(422, "Categorie invalide.")
    if not db.execute("SELECT id FROM buildings WHERE id=?", (building_id,)).fetchone():
        raise HTTPException(422, "Batiment invalide.")
    location = db.execute(
        "SELECT id FROM locations WHERE id=? AND building_id=?",
        (location_id, building_id),
    ).fetchone()
    if not location:
        raise HTTPException(422, "Emplacement invalide pour ce batiment.")


class RegisterInput(BaseModel):
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=10, max_length=128)


class LoginInput(BaseModel):
    email: str
    password: str


class TicketInput(BaseModel):
    title: str = Field(min_length=4, max_length=160)
    description: str = Field(min_length=10, max_length=5000)
    category_id: int
    building_id: int
    location_id: int
    priority: str = "normale"
    recurring: bool = False


class TicketPatch(BaseModel):
    title: str | None = Field(default=None, min_length=4, max_length=160)
    description: str | None = Field(default=None, min_length=10, max_length=5000)


class CommentInput(BaseModel):
    body: str = Field(min_length=1, max_length=3000)
    internal: bool = False


class StatusInput(BaseModel):
    status: str
    reason: str = Field(default="", max_length=1000)
    resolution_note: str = Field(default="", max_length=3000)


class AssignmentInput(BaseModel):
    assignee_id: int | None = None


class ProfileInput(BaseModel):
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)


class PasswordInput(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=128)


class HttpLabInput(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    message: str = Field(min_length=1, max_length=500)


class HttpLabPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    message: str | None = Field(default=None, min_length=1, max_length=500)


HTTP_LAB_RESOURCE: dict | None = {
    "id": 1, "title": "Ressource de démonstration", "message": "État initial",
}
HTTP_LAB_CACHE_RESPONSE = {
    "message": "Réponse stable pour démontrer le cache HTTP",
    "cache_seconds": 30,
}


@app.on_event("startup")
def startup() -> None:
    init_db()


@app.get("/", response_class=HTMLResponse)
def home() -> HTMLResponse:
    return HTMLResponse((ROOT / "static" / "index.html").read_text(encoding="utf-8"))


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


def http_lab_cache_response(request: Request, head_only: bool = False) -> Response:
    """Réponse stable pour essayer MISS, HIT et revalidation du cache."""
    body = json.dumps(HTTP_LAB_CACHE_RESPONSE, ensure_ascii=False, separators=(",", ":"))
    etag = f'"{hashlib.sha256(body.encode("utf-8")).hexdigest()}"'
    headers = {
        "Cache-Control": "public, max-age=30", "ETag": etag,
        "Vary": "Accept", "Content-Length": str(len(body.encode("utf-8"))),
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(
        content=None if head_only else body,
        status_code=200,
        media_type="application/json",
        headers=headers,
    )


@app.get("/api/demo/resource")
def http_lab_get(request: Request) -> Response:
    if HTTP_LAB_RESOURCE is None:
        raise HTTPException(404, "Ressource de démonstration supprimée.")
    return Response(
        content=json.dumps(HTTP_LAB_RESOURCE, ensure_ascii=False, separators=(",", ":")),
        media_type="application/json",
    )


@app.head("/api/demo/resource")
def http_lab_head() -> Response:
    if HTTP_LAB_RESOURCE is None:
        raise HTTPException(404, "Ressource de démonstration supprimée.")
    body = json.dumps(HTTP_LAB_RESOURCE, ensure_ascii=False, separators=(",", ":"))
    return Response(content=None, media_type="application/json", headers={
        "Content-Length": str(len(body.encode("utf-8"))),
    })


@app.get("/api/demo/cache")
def http_lab_cache_get(request: Request) -> Response:
    return http_lab_cache_response(request)


@app.head("/api/demo/cache")
def http_lab_cache_head(request: Request) -> Response:
    return http_lab_cache_response(request, head_only=True)


@app.options("/api/demo/resource")
def http_lab_options() -> Response:
    return Response(status_code=204, headers={
        "Allow": "GET, HEAD, POST, PUT, PATCH, DELETE, OPTIONS",
    })


@app.post("/api/demo/resource", status_code=201)
def http_lab_post(payload: HttpLabInput) -> dict:
    global HTTP_LAB_RESOURCE
    HTTP_LAB_RESOURCE = {"id": 1, **payload.model_dump()}
    return HTTP_LAB_RESOURCE


@app.put("/api/demo/resource")
def http_lab_put(payload: HttpLabInput) -> dict:
    global HTTP_LAB_RESOURCE
    HTTP_LAB_RESOURCE = {"id": 1, **payload.model_dump()}
    return HTTP_LAB_RESOURCE


@app.patch("/api/demo/resource")
def http_lab_patch(payload: HttpLabPatch) -> dict:
    global HTTP_LAB_RESOURCE
    if HTTP_LAB_RESOURCE is None:
        raise HTTPException(404, "Ressource de démonstration supprimée.")
    HTTP_LAB_RESOURCE.update(payload.model_dump(exclude_unset=True, exclude_none=True))
    return HTTP_LAB_RESOURCE


@app.delete("/api/demo/resource", status_code=204)
def http_lab_delete() -> Response:
    global HTTP_LAB_RESOURCE
    if HTTP_LAB_RESOURCE is None:
        raise HTTPException(404, "Ressource de démonstration déjà supprimée.")
    HTTP_LAB_RESOURCE = None
    return Response(status_code=204)


@app.get("/api/demo/accept-html")
def http_lab_accept_html(request: Request) -> Response:
    """Répond en HTML ou 406 si Accept exclut HTML, pour illustrer la négociation."""
    accepted = request.headers.get("accept", "*/*")
    media_ranges = [part.split(";", 1)[0].strip().lower() for part in accepted.split(",")]
    if not any(media_type in {"text/html", "text/*", "*/*"} for media_type in media_ranges):
        return Response(
            content='{"detail":"Cette ressource est disponible en text/html."}',
            status_code=406,
            media_type="application/json",
            headers={"Vary": "Accept"},
        )
    return HTMLResponse(
        "<!doctype html><meta charset='utf-8'><title>Accept</title>"
        "<h1>Réponse HTML acceptée</h1><p>Le serveur a choisi text/html.</p>",
        headers={"Vary": "Accept"},
    )


@app.post("/api/auth/register", status_code=201)
def register(payload: RegisterInput) -> dict:
    if not payload.first_name.strip() or not payload.last_name.strip():
        raise HTTPException(422, "Le prenom et le nom sont obligatoires.")
    email = payload.email.strip().lower()
    if not EMAIL_RE.fullmatch(email):
        raise HTTPException(422, "Adresse email invalide.")
    with connect() as db:
        try:
            cursor = db.execute(
                """INSERT INTO users(first_name, last_name, email, password_hash, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (payload.first_name.strip(), payload.last_name.strip(), email,
                 hash_password(payload.password), now()),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "Cette adresse email est deja utilisee.") from exc
        record_audit(db, cursor.lastrowid, "user.register", "user", str(cursor.lastrowid))
    return {"message": "Compte cree. Vous pouvez vous connecter."}


@app.post("/api/auth/login")
def login(payload: LoginInput, request: Request):
    with connect() as db:
        user = db.execute(
            "SELECT * FROM users WHERE email=? COLLATE NOCASE", (payload.email.strip(),)
        ).fetchone()
        if not user or not verify_password(payload.password, user["password_hash"]):
            raise HTTPException(401, "Email ou mot de passe invalide.")
        if not user["is_active"]:
            raise HTTPException(403, "Ce compte est desactive.")
        token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        db.execute(
            "INSERT INTO sessions(token_hash, user_id, csrf_token, expires_at) VALUES (?, ?, ?, ?)",
            (hashlib.sha256(token.encode()).hexdigest(), user["id"], csrf_token,
             (datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)).isoformat()),
        )
        record_audit(db, user["id"], "auth.login", "user", str(user["id"]))
    response = {"user": public_user(user), "csrf_token": csrf_token}
    from fastapi.responses import JSONResponse
    result = JSONResponse(response)
    result.set_cookie(
        SESSION_COOKIE, token, httponly=True, secure=os.environ.get("FIXIT_COOKIE_SECURE") == "1",
        samesite="lax", max_age=SESSION_HOURS * 3600, path="/",
    )
    return result


@app.post("/api/auth/logout", status_code=204)
def logout(request: Request, user: dict = Depends(require_csrf)):
    token = request.cookies.get(SESSION_COOKIE, "")
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))
        record_audit(db, user["id"], "auth.logout", "user", str(user["id"]))
    from fastapi.responses import Response
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax")
    return response


@app.get("/api/auth/me")
def me(user: dict = Depends(get_current_user)) -> dict:
    return {"user": public_user(user), "csrf_token": user["csrf_token"]}


@app.patch("/api/users/me")
def update_profile(payload: ProfileInput, user: dict = Depends(require_csrf)) -> dict:
    if not payload.first_name.strip() or not payload.last_name.strip():
        raise HTTPException(422, "Le prenom et le nom sont obligatoires.")
    with connect() as db:
        db.execute(
            "UPDATE users SET first_name=?, last_name=? WHERE id=?",
            (payload.first_name.strip(), payload.last_name.strip(), user["id"]),
        )
        record_audit(db, user["id"], "user.profile.update", "user", str(user["id"]))
        updated = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
    return {"user": public_user(updated)}


@app.post("/api/auth/change-password")
def change_password(payload: PasswordInput, user: dict = Depends(require_csrf)):
    with connect() as db:
        row = db.execute("SELECT password_hash FROM users WHERE id=?", (user["id"],)).fetchone()
        if not verify_password(payload.current_password, row["password_hash"]):
            raise HTTPException(401, "Mot de passe actuel incorrect.")
        db.execute(
            "UPDATE users SET password_hash=? WHERE id=?",
            (hash_password(payload.new_password), user["id"]),
        )
        db.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        record_audit(db, user["id"], "user.password.change", "user", str(user["id"]))
    from fastapi.responses import JSONResponse
    response = JSONResponse({"message": "Mot de passe modifie. Reconnectez-vous."})
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax")
    return response


@app.get("/api/categories")
def categories(request: Request) -> Response:
    with connect() as db:
        result = [dict(row) for row in db.execute(
            """SELECT c.id, c.name, c.description, d.name AS department
               FROM categories c LEFT JOIN departments d ON d.id=c.department_id ORDER BY c.name"""
        )]
    body = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    etag = f'"{hashlib.sha256(body.encode()).hexdigest()}"'
    headers = {"ETag": etag, "Cache-Control": "private, max-age=60"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type="application/json", headers=headers)


@app.get("/api/buildings")
def buildings() -> list[dict]:
    with connect() as db:
        return [dict(row) for row in db.execute("SELECT id, name, campus FROM buildings ORDER BY name")]


@app.get("/api/locations")
def locations(building_id: int | None = None) -> list[dict]:
    with connect() as db:
        if building_id is None:
            rows = db.execute(
                """SELECT l.id, l.name, l.building_id, b.name AS building
                   FROM locations l JOIN buildings b ON b.id=l.building_id ORDER BY b.name, l.name"""
            )
        else:
            rows = db.execute(
                """SELECT l.id, l.name, l.building_id, b.name AS building
                   FROM locations l JOIN buildings b ON b.id=l.building_id
                   WHERE l.building_id=? ORDER BY l.name""", (building_id,)
            )
        return [dict(row) for row in rows]


@app.get("/api/services")
def services() -> list[dict]:
    with connect() as db:
        return [dict(row) for row in db.execute("SELECT id, name FROM departments ORDER BY name")]


@app.get("/api/agents")
def agents(user: dict = Depends(get_current_user)) -> list[dict]:
    if user["role"] not in {"agent", "admin"}:
        raise HTTPException(403, "Acces reserve aux agents.")
    with connect() as db:
        return [public_user(row) for row in db.execute(
            "SELECT * FROM users WHERE role IN ('agent','admin') AND is_active=1 ORDER BY last_name"
        )]


@app.post("/api/tickets", status_code=201)
def create_ticket(payload: TicketInput, user: dict = Depends(require_csrf)) -> dict:
    if payload.priority not in PRIORITIES:
        raise HTTPException(422, "Priorite invalide.")
    if not payload.title.strip() or not payload.description.strip():
        raise HTTPException(422, "Le titre et la description sont obligatoires.")
    # Student suggestions are accepted; staff may adjust the priority later.
    with connect() as db:
        validate_ticket_location(db, payload.category_id, payload.building_id, payload.location_id)
        created = now()
        number = f"FC-{datetime.now(timezone.utc):%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"
        cursor = db.execute(
            """INSERT INTO tickets
               (ticket_number, title, description, category_id, building_id, location_id,
                requester_id, priority, recurring, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (number, payload.title.strip(), payload.description.strip(), payload.category_id,
             payload.building_id, payload.location_id, user["id"], payload.priority,
             int(payload.recurring), created, created),
        )
        ticket_id = cursor.lastrowid
        db.execute(
            """INSERT INTO ticket_status_history(ticket_id, actor_id, old_status, new_status, created_at)
               VALUES (?, ?, NULL, 'NOUVEAU', ?)""",
            (ticket_id, user["id"], created),
        )
        notify(db, user["id"], ticket_id, f"Votre signalement {number} a ete cree.")
        record_audit(db, user["id"], "ticket.create", "ticket", number)
        ticket = get_ticket_or_404(db, ticket_id)
        return ticket_dict(db, ticket, user)


@app.get("/api/tickets")
def list_tickets(
    status: str | None = None,
    category_id: int | None = None,
    building_id: int | None = None,
    priority: str | None = None,
    q: str | None = Query(default=None, max_length=120),
    created_after: str | None = None,
    created_before: str | None = None,
    assigned_to_me: bool = False,
    sort: str = "recent",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: dict = Depends(get_current_user),
) -> dict:
    if status and status not in STATUSES:
        raise HTTPException(422, "Statut invalide.")
    if priority and priority not in PRIORITIES:
        raise HTTPException(422, "Priorite invalide.")
    normalized_dates = {}
    for label, date_value in (("created_after", created_after), ("created_before", created_before)):
        if date_value:
            try:
                parsed = datetime.fromisoformat(date_value.replace("Z", "+00:00"))
            except ValueError as exc:
                raise HTTPException(422, f"Date {label} invalide.") from exc
            if len(date_value) == 10 and label == "created_before":
                parsed = parsed.replace(hour=23, minute=59, second=59, microsecond=999999)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            normalized_dates[label] = parsed.astimezone(timezone.utc).isoformat()
    order_by = {
        "recent": "t.created_at DESC",
        "updated": "t.updated_at DESC",
        "priority": "CASE t.priority WHEN 'urgente' THEN 0 WHEN 'elevee' THEN 1 WHEN 'normale' THEN 2 ELSE 3 END, t.created_at DESC",
    }.get(sort)
    if not order_by:
        raise HTTPException(422, "Tri invalide.")
    clauses, values = [], []
    if user["role"] == "student":
        clauses.append("t.requester_id=?")
        values.append(user["id"])
    if assigned_to_me:
        if user["role"] not in {"agent", "admin"}:
            raise HTTPException(403, "Ce filtre est reserve aux agents.")
        clauses.append("t.assignee_id=?")
        values.append(user["id"])
    if status:
        clauses.append("t.status=?")
        values.append(status)
    if category_id:
        clauses.append("t.category_id=?")
        values.append(category_id)
    if building_id:
        clauses.append("t.building_id=?")
        values.append(building_id)
    if priority:
        clauses.append("t.priority=?")
        values.append(priority)
    if created_after:
        clauses.append("t.created_at>=?")
        values.append(normalized_dates["created_after"])
    if created_before:
        clauses.append("t.created_at<=?")
        values.append(normalized_dates["created_before"])
    if q:
        clauses.append("(t.ticket_number LIKE ? OR t.title LIKE ? OR t.description LIKE ?)")
        values.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with connect() as db:
        total = db.execute(f"SELECT COUNT(*) FROM tickets t {where}", values).fetchone()[0]
        rows = db.execute(
            f"""SELECT t.*, c.name AS category, b.name AS building, l.name AS location,
                       u.first_name AS requester_first_name, u.last_name AS requester_last_name,
                       a.first_name AS assignee_first_name, a.last_name AS assignee_last_name
                FROM tickets t JOIN categories c ON c.id=t.category_id
                JOIN buildings b ON b.id=t.building_id JOIN locations l ON l.id=t.location_id
                JOIN users u ON u.id=t.requester_id LEFT JOIN users a ON a.id=t.assignee_id
                {where} ORDER BY {order_by} LIMIT ? OFFSET ?""",
            values + [page_size, (page - 1) * page_size],
        ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["recurring"] = bool(item["recurring"])
            item["requester"] = {
                "id": item.pop("requester_id"),
                "first_name": item.pop("requester_first_name"),
                "last_name": item.pop("requester_last_name"),
            }
            assignee_id = item.get("assignee_id")
            item["assignee"] = (
                {"id": assignee_id, "first_name": item["assignee_first_name"],
                 "last_name": item["assignee_last_name"]} if assignee_id else None
            )
            item.pop("assignee_first_name")
            item.pop("assignee_last_name")
            items.append(item)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@app.get("/api/tickets/{ticket_id}")
def ticket_detail(ticket_id: int, user: dict = Depends(get_current_user)) -> dict:
    with connect() as db:
        ticket = get_ticket_or_404(db, ticket_id)
        ensure_ticket_access(ticket, user)
        return ticket_dict(db, ticket, user)


@app.patch("/api/tickets/{ticket_id}")
def update_ticket(ticket_id: int, payload: TicketPatch,
                  user: dict = Depends(require_csrf)) -> dict:
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(422, "Aucune modification fournie.")
    if any(value is None or not value.strip() for value in changes.values()):
        raise HTTPException(422, "Le titre et la description ne peuvent pas etre vides.")
    with connect() as db:
        ticket = get_ticket_or_404(db, ticket_id)
        ensure_ticket_access(ticket, user)
        if user["role"] != "admin" and (
            user["role"] != "student" or ticket["requester_id"] != user["id"]
            or ticket["status"] != "NOUVEAU" or ticket["assignee_id"] is not None
        ):
            raise HTTPException(409, "Ce signalement ne peut plus etre modifie.")
        updates = {key: value.strip() for key, value in changes.items()}
        updates["updated_at"] = now()
        sql = ", ".join(f"{key}=?" for key in updates)
        db.execute(f"UPDATE tickets SET {sql} WHERE id=?", [*updates.values(), ticket_id])
        record_audit(db, user["id"], "ticket.update", "ticket", ticket["ticket_number"])
        return ticket_dict(db, get_ticket_or_404(db, ticket_id), user)


@app.put("/api/tickets/{ticket_id}")
def replace_ticket(ticket_id: int, payload: TicketInput,
                   user: dict = Depends(require_csrf)) -> dict:
    """Remplace tous les champs modifiables d'un signalement."""
    if payload.priority not in PRIORITIES:
        raise HTTPException(422, "Priorite invalide.")
    if not payload.title.strip() or not payload.description.strip():
        raise HTTPException(422, "Le titre et la description sont obligatoires.")
    with connect() as db:
        ticket = get_ticket_or_404(db, ticket_id)
        ensure_ticket_access(ticket, user)
        if user["role"] != "admin" and (
            user["role"] != "student" or ticket["requester_id"] != user["id"]
            or ticket["status"] != "NOUVEAU" or ticket["assignee_id"] is not None
        ):
            raise HTTPException(409, "Ce signalement ne peut plus etre modifie.")
        validate_ticket_location(
            db, payload.category_id, payload.building_id, payload.location_id,
        )
        db.execute(
            """UPDATE tickets SET title=?, description=?, category_id=?, building_id=?,
               location_id=?, priority=?, recurring=?, updated_at=? WHERE id=?""",
            (payload.title.strip(), payload.description.strip(), payload.category_id,
             payload.building_id, payload.location_id, payload.priority,
             int(payload.recurring), now(), ticket_id),
        )
        record_audit(db, user["id"], "ticket.replace", "ticket", ticket["ticket_number"])
        return ticket_dict(db, get_ticket_or_404(db, ticket_id), user)


@app.delete("/api/tickets/{ticket_id}", status_code=204)
def delete_ticket(ticket_id: int, user: dict = Depends(require_csrf)):
    with connect() as db:
        ticket = get_ticket_or_404(db, ticket_id)
        ensure_ticket_access(ticket, user)
        if user["role"] != "admin" and (
            user["role"] != "student" or ticket["requester_id"] != user["id"]
            or ticket["status"] != "NOUVEAU" or ticket["assignee_id"] is not None
        ):
            raise HTTPException(409, "Seul un signalement nouveau non affecte peut etre annule.")
        files = db.execute(
            "SELECT stored_name FROM ticket_attachments WHERE ticket_id=?", (ticket_id,)
        ).fetchall()
        record_audit(db, user["id"], "ticket.delete", "ticket", ticket["ticket_number"])
        db.execute("DELETE FROM tickets WHERE id=?", (ticket_id,))
    for row in files:
        (UPLOAD_DIR / row["stored_name"]).unlink(missing_ok=True)
    from fastapi.responses import Response
    return Response(status_code=204)


def set_status(db: sqlite3.Connection, ticket: sqlite3.Row, user: dict,
               new_status: str, reason: str = "", resolution_note: str = "") -> None:
    if user["role"] not in {"agent", "admin"}:
        raise HTTPException(403, "Seuls les agents peuvent modifier le statut.")
    if new_status not in STATUSES:
        raise HTTPException(422, "Statut invalide.")
    if new_status not in TRANSITIONS[ticket["status"]]:
        raise HTTPException(409, f"Transition interdite : {ticket['status']} vers {new_status}.")
    if new_status == "REJETE" and not reason.strip():
        raise HTTPException(422, "Un motif est obligatoire pour rejeter un signalement.")
    updated = now()
    db.execute(
        "UPDATE tickets SET status=?, resolution_note=?, updated_at=? WHERE id=?",
        (new_status, resolution_note.strip() or ticket["resolution_note"], updated, ticket["id"]),
    )
    db.execute(
        """INSERT INTO ticket_status_history
           (ticket_id, actor_id, old_status, new_status, reason, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (ticket["id"], user["id"], ticket["status"], new_status, reason.strip(), updated),
    )
    notify(db, ticket["requester_id"], ticket["id"],
           f"Le signalement {ticket['ticket_number']} est maintenant {new_status}.")
    record_audit(db, user["id"], "ticket.status", "ticket", ticket["ticket_number"],
                 f"{ticket['status']} -> {new_status}")


@app.post("/api/tickets/{ticket_id}/status")
def update_status(ticket_id: int, payload: StatusInput,
                  user: dict = Depends(require_csrf)) -> dict:
    with connect() as db:
        ticket = get_ticket_or_404(db, ticket_id)
        set_status(db, ticket, user, payload.status, payload.reason, payload.resolution_note)
        return ticket_dict(db, get_ticket_or_404(db, ticket_id), user)


@app.patch("/api/tickets/{ticket_id}/priority")
def update_priority(ticket_id: int, priority: str = Query(...),
                    user: dict = Depends(require_roles("agent", "admin"))) -> dict:
    if priority not in PRIORITIES:
        raise HTTPException(422, "Priorite invalide.")
    with connect() as db:
        ticket = get_ticket_or_404(db, ticket_id)
        db.execute("UPDATE tickets SET priority=?, updated_at=? WHERE id=?",
                   (priority, now(), ticket_id))
        record_audit(db, user["id"], "ticket.priority", "ticket",
                     ticket["ticket_number"], priority)
        return ticket_dict(db, get_ticket_or_404(db, ticket_id), user)


@app.post("/api/tickets/{ticket_id}/reopen")
def reopen_ticket(ticket_id: int, user: dict = Depends(require_csrf)) -> dict:
    with connect() as db:
        ticket = get_ticket_or_404(db, ticket_id)
        ensure_ticket_access(ticket, user)
        if user["role"] != "student" or ticket["requester_id"] != user["id"]:
            raise HTTPException(403, "Seul le demandeur peut rouvrir le signalement.")
        if ticket["status"] != "RESOLU":
            raise HTTPException(409, "Seul un signalement resolu peut etre rouvert.")
        # The requester may ask for reopening; the status change remains auditable.
        updated = now()
        db.execute("UPDATE tickets SET status='EN_COURS', updated_at=? WHERE id=?",
                   (updated, ticket_id))
        db.execute(
            """INSERT INTO ticket_status_history
               (ticket_id, actor_id, old_status, new_status, reason, created_at)
               VALUES (?, ?, 'RESOLU', 'EN_COURS', 'Reouverture demandee par le demandeur', ?)""",
            (ticket_id, user["id"], updated),
        )
        notify(db, ticket["assignee_id"], ticket_id,
               f"Le signalement {ticket['ticket_number']} a ete rouvert.")
        record_audit(db, user["id"], "ticket.reopen", "ticket", ticket["ticket_number"])
        return ticket_dict(db, get_ticket_or_404(db, ticket_id), user)


@app.post("/api/tickets/{ticket_id}/assign")
def assign_ticket(ticket_id: int, payload: AssignmentInput,
                  user: dict = Depends(require_roles("agent", "admin"))) -> dict:
    with connect() as db:
        ticket = get_ticket_or_404(db, ticket_id)
        assignee_id = payload.assignee_id
        if user["role"] == "agent" and assignee_id not in (None, user["id"]):
            raise HTTPException(403, "Un agent ne peut affecter un ticket qu'a lui-meme.")
        if assignee_id is not None:
            assignee = db.execute(
                "SELECT id FROM users WHERE id=? AND role IN ('agent','admin') AND is_active=1",
                (assignee_id,),
            ).fetchone()
            if not assignee:
                raise HTTPException(422, "Agent introuvable ou inactif.")
        new_status = "ASSIGNE" if assignee_id is not None and ticket["status"] == "NOUVEAU" else ticket["status"]
        updated = now()
        db.execute("UPDATE tickets SET assignee_id=?, status=?, updated_at=? WHERE id=?",
                   (assignee_id, new_status, updated, ticket_id))
        if new_status != ticket["status"]:
            db.execute(
                """INSERT INTO ticket_status_history
                   (ticket_id, actor_id, old_status, new_status, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (ticket_id, user["id"], ticket["status"], new_status, updated),
            )
        action = "affecte" if assignee_id else "desaffecte"
        notify(db, ticket["requester_id"], ticket_id,
               f"Votre signalement {ticket['ticket_number']} a ete {action}.")
        notify(db, assignee_id, ticket_id, f"Le signalement {ticket['ticket_number']} vous est affecte.")
        record_audit(db, user["id"], "ticket.assign", "ticket", ticket["ticket_number"],
                     f"assignee_id={assignee_id}")
        return ticket_dict(db, get_ticket_or_404(db, ticket_id), user)


@app.get("/api/tickets/{ticket_id}/comments")
def list_comments(ticket_id: int, user: dict = Depends(get_current_user)) -> list[dict]:
    with connect() as db:
        ticket = get_ticket_or_404(db, ticket_id)
        ensure_ticket_access(ticket, user)
        rows = db.execute(
            """SELECT c.id, c.body, c.is_internal, c.created_at, u.id AS author_id,
                      u.first_name, u.last_name, u.role
               FROM ticket_comments c JOIN users u ON u.id=c.author_id WHERE c.ticket_id=?
                 AND (?=0 OR c.is_internal=0) ORDER BY c.created_at, c.id""",
            (ticket_id, int(user["role"] == "student")),
        )
        return [dict(row) for row in rows]


@app.post("/api/tickets/{ticket_id}/comments", status_code=201)
def add_comment(ticket_id: int, payload: CommentInput,
                user: dict = Depends(require_csrf)) -> dict:
    if not payload.body.strip():
        raise HTTPException(422, "Le commentaire ne peut pas etre vide.")
    if payload.internal and user["role"] not in {"agent", "admin"}:
        raise HTTPException(403, "Seuls les agents peuvent ajouter une note interne.")
    with connect() as db:
        ticket = get_ticket_or_404(db, ticket_id)
        ensure_ticket_access(ticket, user)
        cursor = db.execute(
            """INSERT INTO ticket_comments(ticket_id, author_id, body, is_internal, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (ticket_id, user["id"], payload.body.strip(), int(payload.internal), now()),
        )
        if user["id"] != ticket["requester_id"] and not payload.internal:
            notify(db, ticket["requester_id"], ticket_id,
                   f"Nouvelle reponse sur le signalement {ticket['ticket_number']}.")
        elif user["id"] == ticket["requester_id"] and ticket["assignee_id"]:
            notify(db, ticket["assignee_id"], ticket_id,
                   f"Nouveau commentaire sur le signalement {ticket['ticket_number']}.")
        record_audit(db, user["id"], "ticket.comment", "ticket", ticket["ticket_number"],
                     "note interne" if payload.internal else "commentaire public")
        row = db.execute(
            """SELECT c.id, c.body, c.is_internal, c.created_at, u.id AS author_id,
                      u.first_name, u.last_name, u.role
               FROM ticket_comments c JOIN users u ON u.id=c.author_id WHERE c.id=?""",
            (cursor.lastrowid,),
        ).fetchone()
        return dict(row)


@app.post("/api/tickets/{ticket_id}/attachments", status_code=201)
async def upload_attachment(ticket_id: int, file: Annotated[UploadFile, File()],
                            user: dict = Depends(require_csrf)) -> dict:
    filename = Path(file.filename or "").name
    suffix = Path(filename).suffix.lower()
    expected = ALLOWED_FILES.get(suffix)
    if not expected or file.content_type != expected[0]:
        raise HTTPException(422, "Format non autorise. Utilisez JPG, PNG, WEBP ou PDF.")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if not content:
        raise HTTPException(422, "Le fichier est vide.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Le fichier depasse la limite de 5 Mo.")
    signature = expected[1]
    if not content.startswith(signature) or (suffix == ".webp" and content[8:12] != b"WEBP"):
        raise HTTPException(422, "Le contenu du fichier ne correspond pas a son format.")
    with connect() as db:
        ticket = get_ticket_or_404(db, ticket_id)
        ensure_ticket_access(ticket, user)
        if user["role"] == "student" and ticket["requester_id"] != user["id"]:
            raise HTTPException(403, "Acces interdit.")
        stored_name = f"{uuid.uuid4().hex}{suffix}"
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        (UPLOAD_DIR / stored_name).write_bytes(content)
        cursor = db.execute(
            """INSERT INTO ticket_attachments
               (ticket_id, uploader_id, original_name, stored_name, content_type, size, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (ticket_id, user["id"], filename[:255], stored_name, expected[0], len(content), now()),
        )
        record_audit(db, user["id"], "ticket.attachment.add", "ticket", ticket["ticket_number"])
        attachment_id = cursor.lastrowid
    return {
        "id": attachment_id, "original_name": filename[:255], "content_type": expected[0],
        "size": len(content), "url": f"/api/tickets/{ticket_id}/attachments/{attachment_id}/download",
    }


@app.get("/api/tickets/{ticket_id}/attachments")
def list_attachments(ticket_id: int, user: dict = Depends(get_current_user)) -> list[dict]:
    with connect() as db:
        ticket = get_ticket_or_404(db, ticket_id)
        ensure_ticket_access(ticket, user)
        rows = db.execute(
            """SELECT id, original_name, content_type, size, created_at
               FROM ticket_attachments WHERE ticket_id=? ORDER BY id""", (ticket_id,)
        )
        return [
            {**dict(row), "url": f"/api/tickets/{ticket_id}/attachments/{row['id']}/download"}
            for row in rows
        ]


@app.get("/api/tickets/{ticket_id}/attachments/{attachment_id}/download")
def download_attachment(ticket_id: int, attachment_id: int,
                        user: dict = Depends(get_current_user)):
    with connect() as db:
        ticket = get_ticket_or_404(db, ticket_id)
        ensure_ticket_access(ticket, user)
        file_row = db.execute(
            """SELECT * FROM ticket_attachments WHERE id=? AND ticket_id=?""",
            (attachment_id, ticket_id),
        ).fetchone()
        if not file_row:
            raise HTTPException(404, "Piece jointe introuvable.")
    path = UPLOAD_DIR / file_row["stored_name"]
    if not path.is_file():
        raise HTTPException(404, "Fichier introuvable sur le serveur.")
    return FileResponse(path, media_type=file_row["content_type"],
                        filename=file_row["original_name"],
                        content_disposition_type="inline" if file_row["content_type"].startswith("image/") else "attachment")


@app.delete("/api/tickets/{ticket_id}/attachments/{attachment_id}", status_code=204)
def delete_attachment(ticket_id: int, attachment_id: int,
                      user: dict = Depends(require_csrf)):
    with connect() as db:
        ticket = get_ticket_or_404(db, ticket_id)
        ensure_ticket_access(ticket, user)
        if user["role"] != "admin" and (
            user["role"] != "student" or ticket["requester_id"] != user["id"]
            or ticket["status"] != "NOUVEAU"
        ):
            raise HTTPException(403, "Suppression non autorisee.")
        row = db.execute(
            "SELECT stored_name FROM ticket_attachments WHERE id=? AND ticket_id=?",
            (attachment_id, ticket_id),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Piece jointe introuvable.")
        db.execute("DELETE FROM ticket_attachments WHERE id=?", (attachment_id,))
        record_audit(db, user["id"], "ticket.attachment.delete", "ticket", ticket["ticket_number"])
    (UPLOAD_DIR / row["stored_name"]).unlink(missing_ok=True)
    from fastapi.responses import Response
    return Response(status_code=204)


@app.get("/api/notifications")
def notifications(unread_only: bool = False, user: dict = Depends(get_current_user)) -> dict:
    with connect() as db:
        unread = db.execute(
            "SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0", (user["id"],)
        ).fetchone()[0]
        where = "AND is_read=0" if unread_only else ""
        rows = db.execute(
            f"""SELECT id, ticket_id, message, is_read, created_at FROM notifications
                WHERE user_id=? {where} ORDER BY created_at DESC LIMIT 100""",
            (user["id"],),
        )
        return {"items": [dict(row) for row in rows], "unread": unread}


@app.patch("/api/notifications/{notification_id}/read", status_code=204)
def mark_notification_read(notification_id: int, user: dict = Depends(require_csrf)):
    with connect() as db:
        cursor = db.execute(
            "UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?",
            (notification_id, user["id"]),
        )
        if cursor.rowcount == 0:
            raise HTTPException(404, "Notification introuvable.")
    from fastapi.responses import Response
    return Response(status_code=204)


@app.post("/api/notifications/read-all", status_code=204)
def mark_all_notifications_read(user: dict = Depends(require_csrf)):
    with connect() as db:
        db.execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (user["id"],))
    from fastapi.responses import Response
    return Response(status_code=204)


@app.get("/api/admin/users")
def admin_users(user: dict = Depends(require_roles("admin"))) -> list[dict]:
    with connect() as db:
        return [public_user(row) for row in db.execute(
            "SELECT * FROM users ORDER BY created_at DESC"
        )]


@app.patch("/api/admin/users/{user_id}/role")
def change_role(user_id: int, role: str = Query(...),
                user: dict = Depends(require_roles("admin"))) -> dict:
    if role not in ROLES:
        raise HTTPException(422, "Role invalide.")
    with connect() as db:
        target = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if not target:
            raise HTTPException(404, "Utilisateur introuvable.")
        if user_id == user["id"] and role != "admin":
            raise HTTPException(409, "Vous ne pouvez pas retirer votre propre role administrateur.")
        db.execute("UPDATE users SET role=? WHERE id=?", (role, user_id))
        record_audit(db, user["id"], "user.role", "user", str(user_id), role)
        updated = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        return {"user": public_user(updated)}


@app.patch("/api/admin/users/{user_id}/active")
def set_user_active(user_id: int, active: bool = Query(...),
                    user: dict = Depends(require_roles("admin"))) -> dict:
    if user_id == user["id"] and not active:
        raise HTTPException(409, "Vous ne pouvez pas desactiver votre propre compte.")
    with connect() as db:
        target = db.execute("SELECT id FROM users WHERE id=?", (user_id,)).fetchone()
        if not target:
            raise HTTPException(404, "Utilisateur introuvable.")
        db.execute("UPDATE users SET is_active=? WHERE id=?", (int(active), user_id))
        if not active:
            db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        record_audit(db, user["id"], "user.active", "user", str(user_id), str(active))
        updated = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        return {"user": public_user(updated)}


@app.get("/api/admin/statistics")
def statistics(user: dict = Depends(require_roles("agent", "admin"))) -> dict:
    with connect() as db:
        by_status = [dict(row) for row in db.execute(
            "SELECT status AS label, COUNT(*) AS count FROM tickets GROUP BY status ORDER BY status"
        )]
        by_category = [dict(row) for row in db.execute(
            """SELECT c.name AS label, COUNT(t.id) AS count FROM categories c
               LEFT JOIN tickets t ON t.category_id=c.id GROUP BY c.id ORDER BY count DESC"""
        )]
        by_building = [dict(row) for row in db.execute(
            """SELECT b.name AS label, COUNT(t.id) AS count FROM buildings b
               LEFT JOIN tickets t ON t.building_id=b.id GROUP BY b.id ORDER BY count DESC"""
        )]
        times = db.execute(
            """SELECT AVG((julianday(first_update)-julianday(created_at))*24) AS avg_assignment_hours,
                      AVG((julianday(resolved_at)-julianday(created_at))*24) AS avg_resolution_hours
               FROM (SELECT t.id, t.created_at,
                     (SELECT MIN(h.created_at) FROM ticket_status_history h
                      WHERE h.ticket_id=t.id AND h.new_status IN ('ASSIGNE','EN_COURS')) AS first_update,
                     (SELECT MIN(h.created_at) FROM ticket_status_history h
                      WHERE h.ticket_id=t.id AND h.new_status='RESOLU') AS resolved_at
                     FROM tickets t)"""
        ).fetchone()
        urgent = db.execute(
            "SELECT COUNT(*) FROM tickets WHERE priority='urgente' AND status NOT IN ('RESOLU','CLOTURE','REJETE')"
        ).fetchone()[0]
        return {
            "by_status": by_status, "by_category": by_category, "by_building": by_building,
            "avg_assignment_hours": times["avg_assignment_hours"],
            "avg_resolution_hours": times["avg_resolution_hours"],
            "urgent_open": urgent,
            "total": db.execute("SELECT COUNT(*) FROM tickets").fetchone()[0],
        }


@app.get("/api/admin/audit-logs")
def audit_logs(limit: int = Query(default=100, ge=1, le=500),
               user: dict = Depends(require_roles("admin"))) -> list[dict]:
    with connect() as db:
        return [dict(row) for row in db.execute(
            """SELECT a.id, a.action, a.object_type, a.object_id, a.details, a.created_at,
                      u.email AS actor_email
               FROM audit_logs a LEFT JOIN users u ON u.id=a.actor_id
               ORDER BY a.created_at DESC LIMIT ?""", (limit,)
        )]


@app.get("/api/admin/tickets/export")
def export_tickets(user: dict = Depends(require_roles("admin"))):
    with connect() as db:
        rows = db.execute(
            """SELECT t.ticket_number, t.title, t.status, t.priority, c.name AS category,
                      b.name AS building, l.name AS location, u.email AS requester,
                      t.created_at, t.updated_at
               FROM tickets t JOIN categories c ON c.id=t.category_id
               JOIN buildings b ON b.id=t.building_id JOIN locations l ON l.id=t.location_id
               JOIN users u ON u.id=t.requester_id ORDER BY t.created_at DESC"""
        ).fetchall()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ticket", "titre", "statut", "priorite", "categorie", "batiment",
                     "emplacement", "demandeur", "cree_le", "modifie_le"])
    for row in rows:
        values = []
        for value in tuple(row):
            text = str(value)
            if text.startswith(("=", "+", "-", "@")):
                text = "'" + text
            values.append(text)
        writer.writerow(values)
    return StreamingResponse(
        iter([output.getvalue().encode("utf-8-sig")]), media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="fixit-campus-tickets.csv"'},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))
