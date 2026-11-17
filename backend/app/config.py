from functools import lru_cache
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')
    database_url: str = 'postgresql+psycopg://harness:harness@db:5432/harness'
    app_secret: str
    public_origin: str = 'http://localhost:8080'
    cookie_secure: bool = False
    agent_mode: str = 'mock'
    aws_region: str = 'us-east-1'
    harness_arn: str = ''
    harness_qualifier: str = 'DEFAULT'
    attachment_model_id: str = 'us.amazon.nova-2-lite-v1:0'
    seed_email: str = 'demo@example.com'
    seed_password: str
    max_concurrent_runs: int = Field(default=4, ge=1, le=32)
    run_timeout_seconds: int = Field(default=900, ge=1, le=900)
    max_handoffs: int = Field(default=8, ge=1, le=20)
    harness_lab_config: dict = Field(default_factory=dict)
    session_idle_seconds: int = Field(default=800, ge=30)
    session_max_seconds: int = Field(default=3200, ge=60)

    @model_validator(mode='after')
    def check_settings(self):
        if len(self.app_secret) < 32 or len(self.seed_password) < 12:
            raise ValueError('APP_SECRET must be >=32 characters; SEED_PASSWORD >=12')
        if self.agent_mode not in ('mock', 'aws'):
            raise ValueError('AGENT_MODE must be mock or aws')
        if self.agent_mode == 'aws' and not self.harness_arn:
            raise ValueError('HARNESS_ARN is required in AWS mode')
        return self


@lru_cache
def settings():
    return Settings()
