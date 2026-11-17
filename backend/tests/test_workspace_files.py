import base64
import hashlib
import io
import json
import zipfile
from pathlib import Path
from uuid import uuid4
from fastapi.testclient import TestClient
from pytest import mark
from app.auth import make_token
from app.db import Event, Session, User
from app.harness import FakeStream
from app.main import app
from app.workspace_snapshot import snapshot


def test_snapshot_excludes_hidden_dependencies_symlinks_binary_and_large_files(tmp_path: Path) -> None:
    root = tmp_path / 'workspace'
    root.mkdir()
    (root / 'main.py').write_text('print("hello")\n')
    (root / '.env').write_text('private')
    (root / 'large.txt').write_text('x' * 65537)
    (root / 'binary.txt').write_bytes(b'\x00binary')
    outside = tmp_path / 'outside.txt'
    outside.write_text('outside')
    (root / 'link.txt').symlink_to(outside)
    (root / 'linked-directory').symlink_to(tmp_path, target_is_directory=True)
    (root / 'venv').mkdir()
    (root / 'venv' / 'dependency.py').write_text('ignored')
    files = snapshot(root)
    assert files == [{'path': 'main.py', 'content': 'print("hello")\n',
                      'sha256': hashlib.sha256(b'print("hello")\n').hexdigest()}]


def test_snapshot_bounds_total_bytes(tmp_path: Path) -> None:
    for index in range(10):
        (tmp_path / f'{index}.txt').write_text('x' * 65536)
    files = snapshot(tmp_path)
    assert len(files) == 4
    assert sum(len(file['content'].encode()) for file in files) == 262144


def test_snapshot_preserves_zip_bytes_and_bounds_archives(tmp_path: Path) -> None:
    archive = tmp_path / 'project.zip'
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr('project/main.py', 'print("hello")\n')
    (tmp_path / 'too-large.zip').write_bytes(b'x' * 1048577)
    (tmp_path / 'link.zip').symlink_to(archive)
    (tmp_path / '.private.zip').write_bytes(archive.read_bytes())
    files = snapshot(tmp_path)
    assert len(files) == 1
    assert files[0]['path'] == 'project.zip'
    assert files[0]['media_type'] == 'application/zip'
    assert base64.b64decode(files[0]['content'], validate=True) == archive.read_bytes()
    assert files[0]['sha256'] == hashlib.sha256(archive.read_bytes()).hexdigest()


def test_snapshot_bounds_total_archive_bytes(tmp_path: Path) -> None:
    for index in range(3):
        (tmp_path / f'{index}.zip').write_bytes(b'x' * 1048576)
    assert len(snapshot(tmp_path)) == 2


@mark.parametrize('stop', ['end_turn', 'max_iterations_exceeded'])
@mark.parametrize('archive', [False, True])
def test_workspace_download_matches_snapshot_and_checks_ownership(signed_in: TestClient, stop: str, archive: bool) -> None:
    content = 'from fastmcp import FastMCP\n'
    raw = content.encode()
    path = 'project/main.py'
    if archive:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as bundle:
            bundle.writestr('project/main.py', content)
        raw = buffer.getvalue()
        path = 'project.zip'
    file = {'path': path, 'content': base64.b64encode(raw).decode('ascii') if archive else content,
            'sha256': hashlib.sha256(raw).hexdigest()}
    if archive:
        file.update(encoding='base64', media_type='application/zip')

    class Harness:
        def invoke(self, session_id: str, actor_id: str, messages: list[dict]) -> FakeStream:
            self.session = session_id
            return FakeStream([
                {'messageStart': {'role': 'assistant'}},
                {'contentBlockStart': {'contentBlockIndex': 0, 'start': {'toolUse': {'toolUseId': 'write-1', 'name': 'write'}}}},
                {'contentBlockStop': {'contentBlockIndex': 0}},
                {'messageStart': {'role': 'user'}},
                {'contentBlockStart': {'contentBlockIndex': 0, 'start': {'toolResult': {'toolUseId': 'write-1', 'status': 'success'}}}},
                {'contentBlockStop': {'contentBlockIndex': 0}},
                {'messageStart': {'role': 'assistant'}},
                {'contentBlockDelta': {'contentBlockIndex': 0, 'delta': {'text': 'The project was created.'}}},
                {'messageStop': {'stopReason': stop}},
            ])

        def recover(self, actor_id: str, context: dict, timeout_seconds: int) -> None:
            raise AssertionError('An incomplete workspace must not receive a generated success summary')

        def snapshot_files(self, session_id: str, timeout_seconds: int) -> list[dict]:
            assert session_id == self.session and 0 < timeout_seconds <= 15
            return [file]

    app.state.runner.harness = Harness()
    cid = signed_in.post('/api/conversations').json()['id']
    rid = signed_in.post(f'/api/conversations/{cid}/runs', json={'message': 'Create a project', 'request_id': str(uuid4())}).json()['run_id']
    events = [json.loads(line) for line in signed_in.get(f'/api/runs/{rid}/events').text.splitlines()]
    artifact = next(event for event in events if event['type'] == 'artifact')
    url = f"/api/runs/{rid}/files/{artifact['sequence']}"
    assert events[-1]['type'] == ('done' if stop == 'end_turn' else 'error')
    if stop != 'end_turn':
        assert 'did not establish a completed, tested deliverable' in ''.join(event.get('text', '') for event in events)
    response = signed_in.get(url)
    assert response.content == raw
    assert response.headers['content-disposition'].endswith("UTF-8''" + path.rsplit('/', 1)[-1])
    if archive:
        assert response.headers['content-type'] == 'application/zip'
        assert 'content' not in artifact
        with zipfile.ZipFile(io.BytesIO(response.content)) as bundle:
            assert bundle.read('project/main.py') == content.encode()
    assert response.headers['x-content-type-options'] == 'nosniff'
    detail = signed_in.get(f'/api/conversations/{cid}').json()
    assert url in detail['messages'][-1]['content']
    assert detail['messages'][-1]['downloads']['/mnt/session/' + path] == url
    assert signed_in.get(f'/api/runs/{rid}/files/1').status_code == 404
    bundle_url = f'/api/runs/{rid}/files.zip'
    captured = signed_in.get(bundle_url)
    if archive:
        assert captured.status_code == 404
    else:
        assert captured.status_code == 200
        assert captured.headers['content-type'] == 'application/zip'
        assert captured.headers['cache-control'] == 'private, no-store'
        with zipfile.ZipFile(io.BytesIO(captured.content)) as bundle:
            assert bundle.namelist() == [path]
            assert bundle.read(path) == raw
    with Session.begin() as db:
        other = User(email='download-other@example.com', password_hash='unused')
        db.add(other)
        db.flush()
        other_id = other.id
    signed_in.cookies.set('harness_session', make_token(other_id), domain='testserver.local', path='/')
    assert signed_in.get(url).status_code == 404
    assert signed_in.get(bundle_url).status_code == 404


@mark.parametrize(('path', 'size', 'status'), [('../escape.py', 5, 422), ('folder\\escape.py', 5, 422), ('large.py', 65537, 413)])
def test_captured_bundle_rejects_unsafe_paths_and_oversized_files(signed_in: TestClient, path: str, size: int, status: int) -> None:
    cid = signed_in.post('/api/conversations').json()['id']
    rid = signed_in.post(f'/api/conversations/{cid}/runs', json={'message': 'hello', 'request_id': str(uuid4())}).json()['run_id']
    signed_in.get(f'/api/runs/{rid}/events')
    with Session.begin() as db:
        db.add(Event(run_id=rid, sequence=10000, payload=json.dumps({'type': 'artifact', 'path': path, 'content': 'x' * size})))
    assert signed_in.get(f'/api/runs/{rid}/files.zip').status_code == status
