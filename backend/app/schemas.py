from datetime import datetime

from pydantic import BaseModel, Field

from .models import UserRole

class LoginRequest(BaseModel):
    tenant: str = Field(default="default", min_length=2, max_length=64)
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=8, max_length=200)


class MessageResponse(BaseModel):
    message: str


class UserOut(BaseModel):
    id: int
    tenant_id: int
    username: str
    role: UserRole

    class Config:
        from_attributes = True


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=8, max_length=200)
    role: UserRole


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    prompt: str = Field(min_length=1, max_length=20_000)


class TaskOut(BaseModel):
    id: int
    tenant_id: int
    owner_id: int
    title: str
    prompt: str
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class RunOut(BaseModel):
    id: int
    tenant_id: int
    task_id: int
    status: str
    celery_task_id: str | None
    started_at: datetime
    finished_at: datetime | None
    report: str | None

    class Config:
        from_attributes = True


class RunDetail(RunOut):
    output: str


class AuditOut(BaseModel):
    id: int
    tenant_id: int
    actor_id: int | None
    action: str
    entity_type: str
    entity_id: str | None
    details: dict | None
    ip_address: str | None
    user_agent: str | None
    created_at: datetime

    class Config:
        from_attributes = True
