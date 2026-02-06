import asyncio
from datetime import datetime, timedelta
from time import sleep

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from .audit import write_audit_log
from .celery_app import celery_app
from .config import settings
from .database import Base, engine, get_db
from .deps import get_current_user, require_roles
from .models import AuditLog, RefreshToken, Run, Task, Tenant, User, UserRole
from .schemas import (
    AuditOut,
    CreateUserRequest,
    LoginRequest,
    MessageResponse,
    RunDetail,
    RunOut,
    TaskCreate,
    TaskOut,
    UserOut,
)
from .security import (
    create_access_token,
    decode_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from .worker_tasks import run_interpreter_task

app = FastAPI(title=settings.app_name)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)


def _cookie_domain() -> str | None:
    return settings.cookie_domain or None


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    response.set_cookie(
        key=settings.access_cookie_name,
        value=access_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.access_token_expire_minutes * 60,
        path="/",
        domain=_cookie_domain(),
    )
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=refresh_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.refresh_token_expire_days * 24 * 60 * 60,
        path="/api/auth",
        domain=_cookie_domain(),
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(settings.access_cookie_name, path="/", domain=_cookie_domain())
    response.delete_cookie(settings.refresh_cookie_name, path="/api/auth", domain=_cookie_domain())


def _issue_refresh_token(db: Session, user: User) -> str:
    raw = generate_refresh_token()
    token = RefreshToken(
        user_id=user.id,
        token_hash=hash_token(raw),
        expires_at=datetime.utcnow() + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(token)
    db.commit()
    return raw


def _rotate_refresh_token(db: Session, current_row: RefreshToken) -> str:
    raw = generate_refresh_token()
    new_row = RefreshToken(
        user_id=current_row.user_id,
        token_hash=hash_token(raw),
        expires_at=datetime.utcnow() + timedelta(days=settings.refresh_token_expire_days),
    )
    current_row.revoked_at = datetime.utcnow()
    db.add(new_row)
    db.flush()
    current_row.replaced_by_id = new_row.id
    db.add(current_row)
    db.commit()
    return raw


@app.on_event("startup")
def on_startup() -> None:
    for _ in range(30):
        try:
            Base.metadata.create_all(bind=engine)
            break
        except Exception:  # noqa: BLE001
            sleep(2)
    else:
        raise RuntimeError("Database is not reachable")

    db = next(get_db())
    try:
        tenant = db.query(Tenant).filter(Tenant.slug == settings.default_tenant_slug).first()
        if not tenant:
            tenant = Tenant(slug=settings.default_tenant_slug, name=settings.default_tenant_name)
            db.add(tenant)
            db.commit()
            db.refresh(tenant)
        user = (
            db.query(User)
            .filter(User.tenant_id == tenant.id, User.username == settings.admin_username)
            .first()
        )
        if not user:
            user = User(
                tenant_id=tenant.id,
                username=settings.admin_username,
                password_hash=hash_password(settings.admin_password),
                role=UserRole.admin,
            )
            db.add(user)
            db.commit()
    finally:
        db.close()


@app.post("/api/auth/login", response_model=UserOut)
def login(payload: LoginRequest, response: Response, request: Request, db: Session = Depends(get_db)) -> UserOut:
    tenant = db.query(Tenant).filter(Tenant.slug == payload.tenant).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    user = (
        db.query(User)
        .filter(User.tenant_id == tenant.id, User.username == payload.username, User.is_active.is_(True))
        .first()
    )
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    access = create_access_token(user_id=user.id, tenant_id=user.tenant_id, role=user.role.value)
    refresh = _issue_refresh_token(db, user)
    _set_auth_cookies(response, access, refresh)
    write_audit_log(
        db=db,
        actor=user,
        tenant_id=user.tenant_id,
        action="auth.login",
        entity_type="user",
        entity_id=str(user.id),
        request=request,
    )
    return user


@app.post("/api/auth/refresh", response_model=MessageResponse)
def refresh_session(response: Response, request: Request, db: Session = Depends(get_db)) -> MessageResponse:
    raw_refresh = request.cookies.get(settings.refresh_cookie_name, "")
    if not raw_refresh:
        raise HTTPException(status_code=401, detail="Missing refresh token")
    token_hash = hash_token(raw_refresh)
    row = (
        db.query(RefreshToken)
        .join(User, User.id == RefreshToken.user_id)
        .filter(
            RefreshToken.token_hash == token_hash,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > datetime.utcnow(),
            User.is_active.is_(True),
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    user = db.query(User).filter(User.id == row.user_id).first()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    new_access = create_access_token(user_id=user.id, tenant_id=user.tenant_id, role=user.role.value)
    new_refresh = _rotate_refresh_token(db, row)
    _set_auth_cookies(response, new_access, new_refresh)
    write_audit_log(
        db=db,
        actor=user,
        tenant_id=user.tenant_id,
        action="auth.refresh",
        entity_type="session",
        entity_id=str(row.id),
        request=request,
    )
    return MessageResponse(message="refreshed")


@app.post("/api/auth/logout", response_model=MessageResponse)
def logout(response: Response, request: Request, db: Session = Depends(get_db)) -> MessageResponse:
    raw_refresh = request.cookies.get(settings.refresh_cookie_name, "")
    raw_access = request.cookies.get(settings.access_cookie_name, "")
    payload = decode_token(raw_access, expected_type="access")
    user = None
    if payload:
        user = db.query(User).filter(User.id == int(payload["sub"])).first()
    if raw_refresh:
        token_hash = hash_token(raw_refresh)
        row = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()
        if row and row.revoked_at is None:
            row.revoked_at = datetime.utcnow()
            db.add(row)
            db.commit()
    _clear_auth_cookies(response)
    if user:
        write_audit_log(
            db=db,
            actor=user,
            tenant_id=user.tenant_id,
            action="auth.logout",
            entity_type="user",
            entity_id=str(user.id),
            request=request,
        )
    return MessageResponse(message="logged out")


@app.get("/api/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return user


@app.get("/api/users", response_model=list[UserOut])
def list_users(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.admin)),
) -> list[UserOut]:
    return (
        db.query(User)
        .filter(User.tenant_id == user.tenant_id)
        .order_by(User.created_at.desc())
        .limit(200)
        .all()
    )


@app.post("/api/users", response_model=UserOut)
def create_user(
    payload: CreateUserRequest,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.admin)),
) -> UserOut:
    exists = (
        db.query(User)
        .filter(User.tenant_id == actor.tenant_id, User.username == payload.username)
        .first()
    )
    if exists:
        raise HTTPException(status_code=409, detail="Username already exists")
    user = User(
        tenant_id=actor.tenant_id,
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    write_audit_log(
        db=db,
        actor=actor,
        tenant_id=actor.tenant_id,
        action="user.create",
        entity_type="user",
        entity_id=str(user.id),
        details={"role": payload.role.value, "username": payload.username},
        request=request,
    )
    return user


@app.post("/api/tasks", response_model=TaskOut)
def create_task(
    payload: TaskCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.admin, UserRole.operator)),
) -> TaskOut:
    task = Task(
        tenant_id=user.tenant_id,
        owner_id=user.id,
        title=payload.title,
        prompt=payload.prompt,
        status="queued",
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    write_audit_log(
        db=db,
        actor=user,
        tenant_id=user.tenant_id,
        action="task.create",
        entity_type="task",
        entity_id=str(task.id),
        request=request,
    )
    return task


@app.get("/api/tasks", response_model=list[TaskOut])
def list_tasks(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[TaskOut]:
    return (
        db.query(Task)
        .filter(Task.tenant_id == user.tenant_id)
        .order_by(Task.created_at.desc())
        .limit(200)
        .all()
    )


@app.post("/api/tasks/{task_id}/start", response_model=RunOut)
def start_task(
    task_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.admin, UserRole.operator)),
) -> RunOut:
    task = db.query(Task).filter(Task.id == task_id, Task.tenant_id == user.tenant_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    run = Run(
        tenant_id=user.tenant_id,
        task_id=task.id,
        requested_by_id=user.id,
        status="queued",
        started_at=datetime.utcnow(),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    celery_result = run_interpreter_task.delay(run.id)
    run.celery_task_id = celery_result.id
    db.add(run)
    db.commit()
    db.refresh(run)

    write_audit_log(
        db=db,
        actor=user,
        tenant_id=user.tenant_id,
        action="run.start",
        entity_type="run",
        entity_id=str(run.id),
        details={"task_id": task.id},
        request=request,
    )
    return run


@app.get("/api/runs", response_model=list[RunOut])
def list_runs(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[RunOut]:
    return (
        db.query(Run)
        .filter(Run.tenant_id == user.tenant_id)
        .order_by(Run.started_at.desc())
        .limit(200)
        .all()
    )


@app.get("/api/runs/{run_id}", response_model=RunDetail)
def get_run(run_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> RunDetail:
    run = db.query(Run).filter(Run.id == run_id, Run.tenant_id == user.tenant_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@app.post("/api/runs/{run_id}/stop", response_model=RunOut)
def stop_run(
    run_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.admin, UserRole.operator)),
) -> RunOut:
    run = db.query(Run).filter(Run.id == run_id, Run.tenant_id == user.tenant_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    if run.status in {"queued", "running"}:
        run.cancel_requested = True
        if run.celery_task_id:
            celery_app.control.revoke(run.celery_task_id, terminate=True, signal="SIGTERM")
        run.status = "stopped"
        run.finished_at = datetime.utcnow()
        db.add(run)
        task = db.query(Task).filter(Task.id == run.task_id).first()
        if task:
            task.status = "stopped"
            db.add(task)
        db.commit()
    write_audit_log(
        db=db,
        actor=user,
        tenant_id=user.tenant_id,
        action="run.stop",
        entity_type="run",
        entity_id=str(run.id),
        request=request,
    )
    return run


@app.get("/api/audit", response_model=list[AuditOut])
def list_audit(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.admin)),
) -> list[AuditOut]:
    return (
        db.query(AuditLog)
        .filter(AuditLog.tenant_id == user.tenant_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .all()
    )


@app.websocket("/ws/runs/{run_id}")
async def stream_run(run_id: int, websocket: WebSocket, token: str = Query(default="")) -> None:
    raw_token = token or websocket.cookies.get(settings.access_cookie_name, "")
    payload = decode_token(raw_token, expected_type="access")
    if not payload:
        await websocket.close(code=1008)
        return

    user_id = int(payload.get("sub", 0))
    tenant_id = int(payload.get("tid", 0))
    if not user_id or not tenant_id:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    cursor = 0
    try:
        while True:
            db = next(get_db())
            try:
                run = db.query(Run).filter(Run.id == run_id, Run.tenant_id == tenant_id).first()
                if not run:
                    await websocket.send_json({"type": "error", "message": "run not found"})
                    await websocket.close(code=1008)
                    return

                output = run.output or ""
                if len(output) > cursor:
                    delta = output[cursor:]
                    cursor = len(output)
                    await websocket.send_json({"type": "chunk", "data": delta})

                await websocket.send_json({"type": "status", "status": run.status, "report": run.report})

                if run.status in {"completed", "failed", "stopped"}:
                    await websocket.close()
                    return
            finally:
                db.close()

            await asyncio.sleep(0.8)
    except WebSocketDisconnect:
        return
