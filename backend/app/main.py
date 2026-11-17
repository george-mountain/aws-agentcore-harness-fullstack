import asyncio
import base64
import hashlib
import io
import json
import logging
import re
import threading
import time
import zipfile
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import PurePosixPath
from uuid import UUID
from urllib.parse import quote
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session as OrmSession
from .auth import COOKIE, current_user, hash_password, make_token, verify_password
from .config import settings
from .db import Attachment, Conversation, Event, Message, Order, Run, Session, User, engine, uid
from .attachments import AttachmentError, MAX_BYTES, MAX_FILES, attachment_dict, validate_attachment
from .harness import AwsHarness, FakeHarness
from .runner import Runner, TERMINAL
from .lab import capabilities

logging.basicConfig(level=logging.INFO)
login_attempts = defaultdict(deque)
login_lock = threading.Lock()


@asynccontextmanager
async def lifespan(app):
    # This starter deliberately supports exactly one backend process.
    lock = engine.connect()
    if engine.dialect.name == 'postgresql':
        if not lock.execute(text('SELECT pg_try_advisory_lock(73501924)')).scalar():
            lock.close()
            raise RuntimeError('Another backend is running. This starter supports one process.')
        lock.commit()
    try:
        with Session.begin() as db:
            email = settings().seed_email.strip().lower()
            user = db.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(email=email, password_hash=hash_password(settings().seed_password))
                db.add(user)
                db.flush()
                orders = [
                    Order(id='TS-1001', user_id=user.id, item='Wireless headphones', status='shipped', delivery='in 2 business days'),
                    Order(id='TS-1002', user_id=user.id, item='USB-C dock', status='processing', delivery='in 4 business days'),
                ]
                for order in orders:
                    if db.get(Order, order.id) is None:
                        db.add(order)
            app.state.dummy_hash = user.password_hash
            for run in db.scalars(select(Run).where(Run.status == 'running')).all():
                run.status, run.finished_at = 'interrupted', time.time()
                conv = db.get(Conversation, run.conversation_id)
                conv.session_id, conv.fresh_session = uid(), True
                conv.session_started_at = time.time()
                records = db.scalars(select(Event).where(Event.run_id == run.id).order_by(Event.sequence)).all()
                partial = ''.join(json.loads(e.payload).get('text', '') for e in records if json.loads(e.payload)['type'] == 'token')
                if partial:
                    db.add(Message(conversation_id=conv.id, role='assistant', content=partial, status='interrupted'))
                sequence = max((e.sequence for e in records), default=0) + 1
                db.add(Event(run_id=run.id, sequence=sequence, payload=json.dumps({
                    'type': 'interrupted', 'message': 'The backend restarted; this run was not replayed.'})))
        app.state.runner = Runner(AwsHarness(settings()) if settings().agent_mode == 'aws' else FakeHarness())
        yield
    finally:
        if hasattr(app.state, 'runner'):
            await asyncio.to_thread(app.state.runner.close)
        lock.close()


app = FastAPI(title='AgentCore Harness Studio', lifespan=lifespan)


@app.middleware('http')
async def origin_guard(request: Request, call_next):
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        # Same-origin cookie authentication: require exact Origin, including on login.
        if request.headers.get('origin') != settings().public_origin:
            return Response('Untrusted request origin', status_code=403)
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'same-origin'
    return response


class Login(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


@app.post('/api/auth/login')
def login(body: Login, request: Request, response: Response):
    email = body.email.strip().lower()
    key = (request.client.host, email)
    now = time.monotonic()
    with login_lock:
        # Bound limiter state; a production identity provider replaces this local limiter.
        if len(login_attempts) > 10000:
            login_attempts.clear()
        attempts = login_attempts[key]
        while attempts and attempts[0] < now - 60:
            attempts.popleft()
        if len(attempts) >= 10:
            raise HTTPException(429, 'Too many login attempts. Wait one minute.')
        attempts.append(now)
    with Session() as db:
        user = db.scalar(select(User).where(User.email == email))
        valid = verify_password(body.password, user.password_hash if user else request.app.state.dummy_hash)
        if not user or not valid:
            raise HTTPException(401, 'Invalid email or password')
        response.set_cookie(COOKIE, make_token(user.id), max_age=8 * 3600,
                            httponly=True, secure=settings().cookie_secure, samesite='strict', path='/')
        return {'id': user.id, 'email': user.email}


@app.post('/api/auth/logout')
def logout(response: Response):
    response.delete_cookie(COOKIE, path='/')
    return {'ok': True}


@app.get('/api/me')
def me(user=Depends(current_user)):
    return {'id': user.id, 'email': user.email, 'mode': settings().agent_mode}


@app.get('/api/capabilities')
def read_capabilities(user: User = Depends(current_user)) -> dict:
    return capabilities(settings())


@app.get('/api/health')
def health():
    with Session() as db:
        db.execute(text('SELECT 1'))
    return {'status': 'ok'}


def owned_conversation(db, conversation_id, user_id, for_update=False):
    query = select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id)
    if for_update:
        query = query.with_for_update()
    conv = db.scalar(query)
    if conv is None:
        raise HTTPException(404, 'Conversation not found')
    return conv


def owned_run(db, run_id, user_id):
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(404, 'Run not found')
    owned_conversation(db, run.conversation_id, user_id)
    return run


def conversation_dict(c):
    return {'id': c.id, 'title': c.title, 'updated_at': c.updated_at, 'pinned': c.pinned, 'archived': c.archived}


@app.get('/api/conversations')
def list_conversations(archived: bool = False, user=Depends(current_user)):
    with Session() as db:
        return [conversation_dict(c) for c in db.scalars(select(Conversation).where(
            Conversation.user_id == user.id, Conversation.archived == archived)
            .order_by(Conversation.pinned.desc(), Conversation.updated_at.desc()).limit(100))]


@app.post('/api/conversations', status_code=201)
def create_conversation(user=Depends(current_user)):
    with Session.begin() as db:
        conv = Conversation(user_id=user.id)
        db.add(conv)
        db.flush()
        return conversation_dict(conv)


class ConversationUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str | None = Field(default=None, min_length=1, max_length=120)
    pinned: bool | None = Field(default=None, strict=True)
    archived: bool | None = Field(default=None, strict=True)

    @field_validator('title', 'pinned', 'archived')
    @classmethod
    def validate_value(cls, value: str | bool | None) -> str | bool:
        if value is None:
            raise ValueError('Fields must not be null')
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError('Title must not be blank')
        return value


@app.patch('/api/conversations/{conversation_id}')
def update_conversation(conversation_id: UUID, body: ConversationUpdate, user: User = Depends(current_user)) -> dict:
    with Session.begin() as db:
        conv = owned_conversation(db, str(conversation_id), user.id, for_update=True)
        if body.archived and db.scalar(select(Run.id).where(Run.conversation_id == conv.id, Run.status == 'running')):
            raise HTTPException(409, 'Stop the current run before archiving this conversation.')
        for name, value in body.model_dump(exclude_unset=True).items():
            setattr(conv, name, value)
        db.flush()
        return conversation_dict(conv)


@app.delete('/api/conversations/{conversation_id}')
def delete_conversation(conversation_id: UUID, user: User = Depends(current_user)) -> dict[str, bool]:
    """Remove a completed conversation and its local messages, runs, and downloads."""
    with Session.begin() as db:
        conv = owned_conversation(db, str(conversation_id), user.id, for_update=True)
        if db.scalar(select(Run.id).where(Run.conversation_id == conv.id, Run.status == 'running')):
            raise HTTPException(409, 'Stop the current run before deleting this conversation.')
        run_ids = select(Run.id).where(Run.conversation_id == conv.id)
        db.execute(delete(Attachment).where(Attachment.conversation_id == conv.id))
        db.execute(delete(Event).where(Event.run_id.in_(run_ids)))
        db.execute(delete(Run).where(Run.conversation_id == conv.id))
        db.execute(delete(Message).where(Message.conversation_id == conv.id))
        db.delete(conv)
    return {'ok': True}


@app.get('/api/conversations/{conversation_id}')
def read_conversation(conversation_id: UUID, user=Depends(current_user)):
    with Session() as db:
        conv = owned_conversation(db, str(conversation_id), user.id)
        messages = db.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id)).all()
        active = db.scalar(select(Run).where(Run.conversation_id == conv.id, Run.status == 'running'))
        attached = defaultdict(list)
        for file in db.scalars(select(Attachment).where(Attachment.conversation_id == conv.id, Attachment.message_id.is_not(None)).order_by(Attachment.created_at, Attachment.id)):
            attached[file.message_id].append(attachment_dict(file))
        return {**conversation_dict(conv), 'messages': [
            {'id': m.id, 'role': m.role, 'content': m.content, 'status': m.status,
             'attachments': attached[m.id],
             'downloads': message_downloads(db, conv.id, m.content) if m.role == 'assistant' else {}} for m in messages
        ], 'active_run_id': active.id if active else None, 'last_run': conversation_activity(db, conv.id)}


def message_downloads(db: OrmSession, conversation_id: str, content: str) -> dict[str, str]:
    """Resolve workspace paths only to artifacts in this answer's owned runs."""
    run_ids = set(re.findall(r'/api/runs/([0-9a-f-]{36})/files/\d+', content))
    if not run_ids:
        return {}
    records = db.scalars(select(Event).join(Run, Event.run_id == Run.id).where(
        Run.conversation_id == conversation_id, Run.id.in_(run_ids)).order_by(Event.sequence)).all()
    downloads = {}
    for record in records:
        artifact = json.loads(record.payload)
        if artifact.get('type') == 'artifact':
            downloads['/mnt/session/' + artifact['path']] = f'/api/runs/{record.run_id}/files/{record.sequence}'
    return downloads


def conversation_activity(db: OrmSession, conversation_id: str) -> dict | None:
    """Restore the latest run's public activity when reopening a conversation."""
    run = db.scalar(select(Run).where(Run.conversation_id == conversation_id).order_by(Run.created_at.desc()).limit(1))
    if run is None:
        return None
    records = db.scalars(select(Event).where(Event.run_id == run.id).order_by(Event.sequence)).all()
    activity = [json.loads(record.payload) for record in records]
    return {'id': run.id, 'status': run.status, 'events': [event for event in activity if event['type'] in {'tool', 'hook', 'usage', 'error', 'interrupted'}]}


class Prompt(BaseModel):
    model_config = ConfigDict(extra='forbid')
    message: str = Field(default='', max_length=12000)
    request_id: UUID
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=MAX_FILES)


@app.post('/api/conversations/{conversation_id}/runs', status_code=202)
def start_run(conversation_id: UUID, body: Prompt, request: Request, user=Depends(current_user)):
    if not body.message.strip() and not body.attachment_ids:
        raise HTTPException(422, 'Message must not be blank')
    attachment_ids = {str(item) for item in body.attachment_ids}
    if len(attachment_ids) != len(body.attachment_ids):
        raise HTTPException(422, 'Each attachment may be included only once.')
    message = body.message.strip() or 'Please describe and analyze the attached files.'
    runner = request.app.state.runner
    reserved = False
    try:
        with Session.begin() as db:
            conv = owned_conversation(db, str(conversation_id), user.id, for_update=True)
            previous = db.scalar(select(Run).where(Run.request_id == str(body.request_id)))
            if previous:
                previous_files = set(db.scalars(select(Attachment.id).where(Attachment.run_id == previous.id)))
                if previous.conversation_id != conv.id or previous.prompt != message or previous_files != attachment_ids:
                    raise HTTPException(409, 'Request ID was already used for another request')
                return {'run_id': previous.id, 'status': previous.status}
            if conv.archived:
                raise HTTPException(409, 'Restore this conversation before sending a new message.')
            if db.scalar(select(Run.id).where(Run.conversation_id == conv.id, Run.status == 'running')):
                raise HTTPException(409, 'Wait for the current turn to finish')
            files = db.scalars(select(Attachment).where(Attachment.id.in_(attachment_ids), Attachment.conversation_id == conv.id, Attachment.run_id.is_(None))).all()
            if len(files) != len(attachment_ids):
                raise HTTPException(422, 'An attachment is unavailable or already sent. Attach the file again.')
            if not runner.slots.acquire(blocking=False):
                raise HTTPException(429, 'All agent slots are busy. Try again shortly.')
            reserved = True
            if time.time() - conv.updated_at > settings().session_idle_seconds or time.time() - conv.session_started_at > settings().session_max_seconds:
                conv.session_id, conv.fresh_session = uid(), True
                conv.session_started_at = time.time()
            conv.updated_at = time.time()
            if conv.title == 'New conversation':
                conv.title = (body.message.strip() or files[0].name)[:80]
            run = Run(conversation_id=conv.id, prompt=message, request_id=str(body.request_id))
            db.add(run)
            user_message = Message(conversation_id=conv.id, role='user', content=message)
            db.add(user_message)
            db.flush()
            for file in files:
                file.message_id, file.run_id = user_message.id, run.id
            run_id = run.id
        runner.submit(run_id)
        reserved = False
        return {'run_id': run_id, 'status': 'running'}
    finally:
        if reserved:
            runner.slots.release()


def save_attachment(conversation_id: str, user_id: str, filename: str, content: bytes) -> dict:
    """Validate and store a bounded draft attachment under the conversation lock."""
    try:
        filename, media_type = validate_attachment(filename, content)
    except AttachmentError as exc:
        raise HTTPException(422, str(exc)) from exc
    with Session.begin() as db:
        conv = owned_conversation(db, conversation_id, user_id, for_update=True)
        if conv.archived:
            raise HTTPException(409, 'Restore this conversation before attaching files.')
        db.execute(delete(Attachment).where(Attachment.conversation_id == conv.id, Attachment.run_id.is_(None), Attachment.created_at < time.time() - 86400))
        count = db.scalar(select(func.count()).select_from(Attachment).where(Attachment.conversation_id == conv.id, Attachment.run_id.is_(None)))
        if count >= MAX_FILES:
            raise HTTPException(409, 'You can attach up to 4 files per message. Remove a draft attachment first.')
        file = Attachment(conversation_id=conv.id, name=filename, media_type=media_type, size=len(content),
                          sha256=hashlib.sha256(content).hexdigest(), content=content)
        db.add(file)
        db.flush()
        return attachment_dict(file)


@app.post('/api/conversations/{conversation_id}/attachments', status_code=201)
async def upload_attachment(conversation_id: UUID, request: Request, filename: str = Query(min_length=1, max_length=240), user: User = Depends(current_user)) -> dict:
    """Read an authenticated upload with a streaming size bound, including chunked requests."""
    with Session() as db:
        owned_conversation(db, str(conversation_id), user.id)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, 'Files must be no larger than 3 MB each.')
        data.extend(chunk)
    return await asyncio.to_thread(save_attachment, str(conversation_id), user.id, filename, bytes(data))


@app.get('/api/conversations/{conversation_id}/attachments')
def draft_attachments(conversation_id: UUID, user: User = Depends(current_user)) -> list[dict]:
    with Session() as db:
        owned_conversation(db, str(conversation_id), user.id)
        return [attachment_dict(file) for file in db.scalars(select(Attachment).where(
            Attachment.conversation_id == str(conversation_id), Attachment.run_id.is_(None),
            Attachment.created_at >= time.time() - 86400).order_by(Attachment.created_at, Attachment.id))]


@app.get('/api/attachments/{attachment_id}')
def download_attachment(attachment_id: UUID, preview: bool = False, user: User = Depends(current_user)) -> Response:
    with Session() as db:
        file = db.get(Attachment, str(attachment_id))
        if file is None:
            raise HTTPException(404, 'Attachment not found')
        owned_conversation(db, file.conversation_id, user.id)
        inline = preview and file.media_type.startswith('image/')
        return Response(file.content, media_type=file.media_type if inline else 'application/octet-stream', headers={
            'Content-Disposition': ('inline' if inline else 'attachment') + "; filename*=UTF-8''" + quote(file.name, safe=''),
            'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
            'Content-Security-Policy': "default-src 'none'; sandbox",
        })


@app.delete('/api/attachments/{attachment_id}')
def remove_attachment(attachment_id: UUID, user: User = Depends(current_user)) -> dict[str, bool]:
    with Session.begin() as db:
        file = db.get(Attachment, str(attachment_id))
        if file is None:
            raise HTTPException(404, 'Attachment not found')
        owned_conversation(db, file.conversation_id, user.id, for_update=True)
        db.refresh(file)
        if file.run_id is not None:
            raise HTTPException(409, 'Sent attachments belong to the conversation. Delete the conversation to remove them.')
        db.delete(file)
    return {'ok': True}


@app.post('/api/runs/{run_id}/cancel')
def cancel(run_id: UUID, user=Depends(current_user)):
    with Session.begin() as db:
        run = owned_run(db, str(run_id), user.id)
        if run.status == 'running':
            run.cancel_requested = True
    return {'ok': True}


@app.get('/api/runs/{run_id}/files/{sequence}')
def download_file(run_id: UUID, sequence: int, user: User = Depends(current_user)) -> Response:
    """Download a persisted workspace snapshot owned by the authenticated user."""
    with Session() as db:
        owned_run(db, str(run_id), user.id)
        record = db.scalar(select(Event).where(Event.run_id == str(run_id), Event.sequence == sequence))
        file = json.loads(record.payload) if record else {}
        if file.get('type') != 'artifact':
            raise HTTPException(status_code=404, detail='File not found.')
        name = file['path'].rsplit('/', 1)[-1]
        data = base64.b64decode(file['content'], validate=True) if file.get('encoding') == 'base64' else file['content'].encode('utf-8')
        media_type = 'application/zip' if file.get('media_type') == 'application/zip' else 'application/octet-stream'
        return Response(content=data, media_type=media_type, headers={
            'Content-Disposition': "attachment; filename*=UTF-8''" + quote(name, safe=''),
            'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
            'ETag': '"' + file['sha256'] + '"',
        })


@app.get('/api/runs/{run_id}/files.zip')
def download_captured_files(run_id: UUID, user: User = Depends(current_user)) -> Response:
    """Bundle the persisted text snapshots, without uncaptured files or dependency directories."""
    buffer = io.BytesIO()
    count = total = 0
    with Session() as db, zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as bundle:
        owned_run(db, str(run_id), user.id)
        records = db.scalars(select(Event).where(Event.run_id == str(run_id)).order_by(Event.sequence))
        for record in records:
            file = json.loads(record.payload)
            if file.get('type') != 'artifact' or file.get('encoding') == 'base64':
                continue
            path = PurePosixPath(file['path'])
            if not path.parts or path.is_absolute() or '..' in path.parts or '\\' in file['path'] or ':' in file['path']:
                raise HTTPException(status_code=422, detail='A captured file path cannot be safely packaged.')
            data = file['content'].encode('utf-8')
            count += 1
            total += len(data)
            if count > 20 or len(data) > 65536 or total > 262144:
                raise HTTPException(status_code=413, detail='Captured files exceed the download bundle limit.')
            bundle.writestr(path.as_posix(), data)
    if not count:
        raise HTTPException(status_code=404, detail='No captured source files are available.')
    return Response(content=buffer.getvalue(), media_type='application/zip', headers={
        'Content-Disposition': f'attachment; filename="captured-files-{run_id}.zip"',
        'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
    })


def read_events(run_id, after):
    with Session() as db:
        run = db.get(Run, run_id)
        events = db.scalars(select(Event).where(Event.run_id == run_id, Event.sequence > after)
                            .order_by(Event.sequence).limit(100)).all()
        payloads = []
        for event in events:
            payload = json.loads(event.payload)
            if payload.get('type') == 'artifact' and payload.get('encoding') == 'base64':
                payload.pop('content', None)
            payloads.append((event.sequence, payload))
        return payloads, run.status


@app.get('/api/runs/{run_id}/events')
def stream_events(run_id: UUID, request: Request, after: int = Query(default=0, ge=0), user=Depends(current_user)):
    with Session() as db:
        owned_run(db, str(run_id), user.id)

    async def generate():
        cursor, heartbeat = after, time.monotonic()
        while not await request.is_disconnected():
            events, status = await asyncio.to_thread(read_events, str(run_id), cursor)
            for sequence, payload in events:
                cursor = sequence
                yield json.dumps({'sequence': sequence, **payload}) + '\n'
            if status in TERMINAL and len(events) < 100:
                return
            if time.monotonic() - heartbeat >= 10:
                yield json.dumps({'type': 'heartbeat'}) + '\n'
                heartbeat = time.monotonic()
            await asyncio.sleep(0.15)
    return StreamingResponse(generate(), media_type='application/x-ndjson', headers={
        'Cache-Control': 'no-cache, no-transform', 'X-Accel-Buffering': 'no'})
