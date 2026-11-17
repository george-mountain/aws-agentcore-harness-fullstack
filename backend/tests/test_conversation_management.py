import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from uuid import uuid4
from fastapi.testclient import TestClient
from pytest import mark
from sqlalchemy import select
from app.auth import make_token
from app.db import Conversation, Event, Message, Run, Session, User


def test_rename_pin_archive_and_restore_persist(signed_in: TestClient) -> None:
    first = signed_in.post('/api/conversations').json()['id']
    second = signed_in.post('/api/conversations').json()['id']
    response = signed_in.patch(f'/api/conversations/{first}', json={'title': '  Useful research  ', 'pinned': True})
    assert response.status_code == 200
    assert response.json()['title'] == 'Useful research'
    assert signed_in.get('/api/conversations').json()[0]['id'] == first
    assert signed_in.get(f'/api/conversations/{first}').json()['pinned'] is True
    assert signed_in.patch(f'/api/conversations/{first}', json={'archived': True}).status_code == 200
    assert [c['id'] for c in signed_in.get('/api/conversations').json()] == [second]
    assert [c['id'] for c in signed_in.get('/api/conversations?archived=true').json()] == [first]
    assert signed_in.get(f'/api/conversations/{first}').status_code == 200
    assert signed_in.post(f'/api/conversations/{first}/runs', json={'message': 'Hello', 'request_id': str(uuid4())}).status_code == 409
    assert signed_in.patch(f'/api/conversations/{first}', json={'archived': False, 'pinned': False}).status_code == 200
    assert signed_in.get('/api/conversations?archived=true').json() == []
    detail = signed_in.get(f'/api/conversations/{first}').json()
    assert detail['title'] == 'Useful research' and not detail['archived'] and not detail['pinned']


@mark.parametrize('changes', [{'title': ''}, {'title': '   '}, {'title': 'x' * 121}, {'title': None}, {'pinned': None}, {'archived': 'yes'}, {'user_id': 'other'}])
def test_invalid_conversation_changes_are_rejected(signed_in: TestClient, changes: dict) -> None:
    cid = signed_in.post('/api/conversations').json()['id']
    assert signed_in.patch(f'/api/conversations/{cid}', json=changes).status_code == 422
    assert signed_in.get(f'/api/conversations/{cid}').json()['title'] == 'New conversation'


def test_delete_removes_only_owned_conversation_and_downloads(signed_in: TestClient) -> None:
    cid = signed_in.post('/api/conversations').json()['id']
    keep = signed_in.post('/api/conversations').json()['id']
    with Session.begin() as db:
        run = Run(conversation_id=cid, prompt='Test', request_id=str(uuid4()), status='done')
        db.add(run)
        db.flush()
        rid = run.id
        db.add(Message(conversation_id=cid, role='assistant', content='Saved answer'))
        db.add(Event(run_id=rid, sequence=1, payload=json.dumps({'type': 'artifact', 'path': 'file.txt', 'content': 'Saved file', 'sha256': 'test'})))
    url = f'/api/runs/{rid}/files/1'
    assert signed_in.get(url).status_code == 200
    assert signed_in.delete(f'/api/conversations/{cid}').status_code == 200
    assert signed_in.get(f'/api/conversations/{cid}').status_code == 404
    assert signed_in.get(url).status_code == 404
    assert signed_in.get(f'/api/runs/{rid}/events').status_code == 404
    assert signed_in.get(f'/api/conversations/{keep}').status_code == 200
    with Session() as db:
        assert db.get(Conversation, cid) is None
        assert db.get(Run, rid) is None
        assert db.scalar(select(Message).where(Message.conversation_id == cid)) is None
        assert db.scalar(select(Event).where(Event.run_id == rid)) is None


def test_active_run_prevents_archive_and_delete(signed_in: TestClient) -> None:
    cid = signed_in.post('/api/conversations').json()['id']
    with Session.begin() as db:
        db.add(Run(conversation_id=cid, prompt='Still working', request_id=str(uuid4())))
    assert signed_in.delete(f'/api/conversations/{cid}').status_code == 409
    assert signed_in.patch(f'/api/conversations/{cid}', json={'archived': True}).status_code == 409
    assert signed_in.patch(f'/api/conversations/{cid}', json={'title': 'Working', 'pinned': True}).status_code == 200
    assert signed_in.get(f'/api/conversations/{cid}').json()['archived'] is False


def test_conversation_mutations_require_owner_and_same_origin(signed_in: TestClient) -> None:
    cid = signed_in.post('/api/conversations').json()['id']
    for method, body in [('PATCH', {'title': 'No'}), ('DELETE', None)]:
        assert signed_in.request(method, f'/api/conversations/{cid}', json=body, headers={'origin': 'https://other.example'}).status_code == 403
    with Session.begin() as db:
        other = User(email='conversation-other@example.com', password_hash='unused')
        db.add(other)
        db.flush()
        other_id = other.id
    signed_in.cookies.set('harness_session', make_token(other_id), domain='testserver.local', path='/')
    assert signed_in.patch(f'/api/conversations/{cid}', json={'title': 'No', 'pinned': True, 'archived': True}).status_code == 404
    assert signed_in.delete(f'/api/conversations/{cid}').status_code == 404
    assert signed_in.get('/api/conversations?archived=true').json() == []
    signed_in.post('/api/auth/logout')
    assert signed_in.delete(f'/api/conversations/{cid}').status_code == 401
    assert signed_in.patch(f'/api/conversations/{cid}', json={'title': 'No'}).status_code == 401


def test_management_migration_preserves_existing_conversations(tmp_path: Path) -> None:
    database = tmp_path / 'migration.db'
    environment = {**os.environ, 'DATABASE_URL': f'sqlite:///{database}'}
    subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', '001'], env=environment, check=True, capture_output=True)
    with sqlite3.connect(database) as connection:
        connection.execute("INSERT INTO users VALUES ('owner', 'migration@example.com', 'unused')")
        connection.execute("INSERT INTO conversations VALUES ('conversation', 'owner', 'Keep my title', 'session', 1, 123, 123)")
    subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'], env=environment, check=True, capture_output=True)
    with sqlite3.connect(database) as connection:
        assert connection.execute('SELECT title, pinned, archived FROM conversations').fetchone() == ('Keep my title', 0, 0)
