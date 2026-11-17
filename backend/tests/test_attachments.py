import io
import json
from uuid import uuid4
from unittest.mock import Mock
import pytest
from PIL import Image
from app.attachments import AttachmentError, MAX_BYTES, attachment_context, validate_attachment
from app.auth import make_token
from app.config import settings
from app.db import Attachment, Conversation, Message, Run, Session, User
from app.main import app


def image_bytes() -> bytes:
    output = io.BytesIO()
    Image.new('RGB', (20, 20), 'red').save(output, format='PNG')
    return output.getvalue()


def upload(client, cid: str, name: str = 'picture.png', data: bytes | None = None):
    return client.post(f'/api/conversations/{cid}/attachments', params={'filename': name},
                       content=image_bytes() if data is None else data, headers={'Content-Type': 'application/octet-stream'})


def test_upload_download_preview_and_owner_isolation(signed_in) -> None:
    cid = signed_in.post('/api/conversations').json()['id']
    response = upload(signed_in, cid)
    assert response.status_code == 201
    file = response.json()
    assert 'content' not in file
    downloaded = signed_in.get(file['url'])
    assert downloaded.content == image_bytes()
    assert 'attachment;' in downloaded.headers['content-disposition']
    preview = signed_in.get(file['preview_url'])
    assert preview.headers['content-type'] == 'image/png'
    assert 'no-store' in preview.headers['cache-control']
    with Session.begin() as db:
        other = User(email='other@example.com', password_hash='unused')
        db.add(other)
        db.flush()
        other_id = other.id
    signed_in.cookies.set('harness_session', make_token(other_id), domain='testserver.local', path='/')
    assert signed_in.get(file['url']).status_code == 404
    assert signed_in.delete(file['url']).status_code == 404
    assert upload(signed_in, cid).status_code == 404
    assert signed_in.get(f'/api/conversations/{cid}/attachments').status_code == 404


@pytest.mark.parametrize('name, data', [('fake.png', b'not an image'), ('file.pdf', b'%PDF-fake'), ('evil.svg', b'<svg/>'), ('app.zip', b'PK'), ('binary.txt', b'\x00binary'), ('bad.txt', b'\xff'), ('large.txt', b'a' * 102401)])
def test_reject_invalid_files(signed_in, name: str, data: bytes) -> None:
    cid = signed_in.post('/api/conversations').json()['id']
    assert upload(signed_in, cid, name, data).status_code == 422


def test_stream_size_bound_count_and_draft_removal(signed_in) -> None:
    cid = signed_in.post('/api/conversations').json()['id']
    assert upload(signed_in, cid, 'large.png', b'x' * (MAX_BYTES + 1)).status_code == 413
    files = [upload(signed_in, cid).json() for _ in range(4)]
    assert upload(signed_in, cid).status_code == 409
    assert len(signed_in.get(f'/api/conversations/{cid}/attachments').json()) == 4
    assert signed_in.delete(files[0]['url']).status_code == 200
    assert signed_in.get(files[0]['url']).status_code == 404
    assert upload(signed_in, cid).status_code == 201


def test_image_dimensions_and_name_validation() -> None:
    output = io.BytesIO()
    Image.new('RGB', (8001, 1)).save(output, format='PNG')
    with pytest.raises(AttachmentError):
        validate_attachment('large.png', output.getvalue())
    with pytest.raises(AttachmentError):
        validate_attachment('bad\n.txt', b'text')
    assert validate_attachment('../../source.py', b'print(42)') == ('source.py', 'text/plain')


def test_attach_send_idempotency_restore_and_delete(signed_in, monkeypatch) -> None:
    cid = signed_in.post('/api/conversations').json()['id']
    file = upload(signed_in, cid, 'code.py', b'print("attachment-secret-value")').json()
    received = []
    original = app.state.runner.harness.invoke

    def invoke(session: str, actor: str, messages: list[dict]):
        received.append(messages)
        return original(session, actor, messages)

    monkeypatch.setattr(app.state.runner.harness, 'invoke', invoke)
    body = {'request_id': str(uuid4()), 'attachment_ids': [file['id']]}
    response = signed_in.post(f'/api/conversations/{cid}/runs', json=body)
    assert response.status_code == 202
    rid = response.json()['run_id']
    assert signed_in.post(f'/api/conversations/{cid}/runs', json=body).json()['run_id'] == rid
    events = [json.loads(line) for line in signed_in.get(f'/api/runs/{rid}/events').text.splitlines()]
    assert events[-1]['type'] == 'done'
    assert 'attachment-secret-value' in received[0][-1]['content'][0]['text']
    assert 'attachment-secret-value' not in json.dumps(events)
    assert signed_in.post(f'/api/conversations/{cid}/runs', json={**body, 'attachment_ids': []}).status_code == 422
    assert signed_in.post(f'/api/conversations/{cid}/runs', json={**body, 'message': 'changed'}).status_code == 409
    assert signed_in.delete(file['url']).status_code == 409
    saved = signed_in.get(f'/api/conversations/{cid}').json()['messages'][0]
    assert saved['attachments'][0]['id'] == file['id']
    assert signed_in.get(f'/api/conversations/{cid}/attachments').json() == []
    with Session.begin() as db:
        db.get(Conversation, cid).fresh_session = True
    followup = signed_in.post(f'/api/conversations/{cid}/runs', json={'message': 'Explain the attached code', 'request_id': str(uuid4())}).json()
    signed_in.get(f'/api/runs/{followup["run_id"]}/events')
    assert 'attachment-secret-value' in received[-1][-1]['content'][0]['text']
    assert signed_in.delete(f'/api/conversations/{cid}').status_code == 200
    assert signed_in.get(file['url']).status_code == 404


def test_foreign_used_duplicate_and_archived_attachments(signed_in) -> None:
    cid = signed_in.post('/api/conversations').json()['id']
    other = signed_in.post('/api/conversations').json()['id']
    file = upload(signed_in, cid).json()
    body = {'message': 'Analyze', 'request_id': str(uuid4()), 'attachment_ids': [file['id']]}
    assert signed_in.post(f'/api/conversations/{other}/runs', json=body).status_code == 422
    assert signed_in.post(f'/api/conversations/{cid}/runs', json={**body, 'attachment_ids': [file['id']] * 2}).status_code == 422
    assert signed_in.patch(f'/api/conversations/{cid}', json={'archived': True}).status_code == 200
    assert upload(signed_in, cid).status_code == 409


def test_native_converse_image_bytes_and_followup(signed_in, monkeypatch) -> None:
    cid = signed_in.post('/api/conversations').json()['id']
    file = upload(signed_in, cid).json()
    with Session.begin() as db:
        message = Message(conversation_id=cid, role='user', content='Image question')
        run = Run(conversation_id=cid, request_id=str(uuid4()), prompt='Image question', status='done')
        db.add_all([message, run])
        db.flush()
        record = db.get(Attachment, file['id'])
        record.message_id, record.run_id = message.id, run.id
    client = Mock()
    client.converse.return_value = {'output': {'message': {'content': [{'text': 'The image is red.'}]}}, 'usage': {'inputTokens': 10, 'outputTokens': 8}, 'stopReason': 'end_turn'}
    monkeypatch.setattr('app.attachments.boto3.client', lambda *args, **kwargs: client)
    config = settings().model_copy(update={'agent_mode': 'aws'})
    events = []
    context = attachment_context(cid, 'followup-run', 'What color is the image?', [], config,
        lambda kind, **data: events.append({'type': kind, **data}), lambda: None)
    request = client.converse.call_args.kwargs
    image = next(block['image'] for block in request['messages'][0]['content'] if 'image' in block)
    assert image['source']['bytes'] == image_bytes()
    assert image['format'] == 'png'
    assert 'The image is red.' in context
    assert '"current": false' in context
    assert any(event['type'] == 'usage' for event in events)
    assert client.close.called
