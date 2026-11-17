import os
import tempfile
from pathlib import Path

# Set before importing the application; no AWS credentials/network needed.
TEST_DIR = tempfile.TemporaryDirectory(prefix='harness-tests-')
os.environ.update(DATABASE_URL=f'sqlite:///{Path(TEST_DIR.name) / "test.db"}',
                  APP_SECRET='a' * 48, SEED_PASSWORD='test-password-123456',
                  AGENT_MODE='mock', PUBLIC_ORIGIN='http://testserver', COOKIE_SECURE='false')

import pytest
from fastapi.testclient import TestClient
from app.db import Base, engine
from app.main import app, login_attempts

@pytest.fixture
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    login_attempts.clear()
    with TestClient(app) as c:
        c.headers['origin'] = 'http://testserver'
        yield c

@pytest.fixture
def signed_in(client):
    response = client.post('/api/auth/login', json={
        'email': 'demo@example.com', 'password': 'test-password-123456'})
    assert response.status_code == 200
    return client
