from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Agent Wrapper API"
    jwt_secret: str = "change-me-in-env"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 14

    database_url: str = "mysql+pymysql://agent:agent@localhost:3306/agent_wrapper"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    interpreter_bin: str = "interpreter"
    interpreter_model: str = "gpt-5.2"
    interpreter_api_key: str = ""

    access_cookie_name: str = "aw_access"
    refresh_cookie_name: str = "aw_refresh"
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    cookie_domain: str = ""

    default_tenant_slug: str = "default"
    default_tenant_name: str = "Default Tenant"
    admin_username: str = "admin"
    admin_password: str = "admin12345"

    cors_origins: str = "http://localhost:3000"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings()
