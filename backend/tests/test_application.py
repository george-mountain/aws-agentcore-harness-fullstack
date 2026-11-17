import json
import time
from uuid import uuid4
import pytest
from botocore.exceptions import NoCredentialsError, PartialCredentialsError
from fastapi.testclient import TestClient
from pytest import MonkeyPatch
from sqlalchemy import select
from app.auth import hash_password, make_token
from app.db import Conversation, Event, Message, Order, Run, Session, User
from app.harness import FakeStream
from app.main import app
from app.tools import execute_tool

def conversation(client):
    r = client.post('/api/conversations')
    assert r.status_code == 201
    return r.json()['id']

def start(client, cid, prompt='Check order TS-1001', request_id=None):
    return client.post(f'/api/conversations/{cid}/runs', json={
        'message': prompt, 'request_id': request_id or str(uuid4())})

def events(client, rid, after=0):
    r = client.get(f'/api/runs/{rid}/events?after={after}')
    assert r.status_code == 200
    return [json.loads(line) for line in r.text.splitlines() if line]

def test_auth_and_origin(client):
    assert client.get('/api/me').status_code == 401
    assert client.post('/api/conversations', headers={'origin':'https://evil.example'}).status_code == 403
    assert client.post('/api/auth/login', json={'email':'demo@example.com','password':'bad'}).status_code == 401
    r = client.post('/api/auth/login', json={'email':'demo@example.com','password':'test-password-123456'})
    assert 'HttpOnly' in r.headers['set-cookie'] and 'SameSite=strict' in r.headers['set-cookie']
    assert client.get('/api/me').json()['mode'] == 'mock'
    assert client.post('/api/auth/logout').status_code == 200
    assert client.get('/api/me').status_code == 401

def test_real_business_tool_handoff_and_replay(signed_in):
    c = signed_in; cid = conversation(c)
    rid = start(c, cid).json()['run_id']
    stream = events(c, rid)
    assert stream[-1]['type'] == 'done'
    assert [e['state'] for e in stream if e['type'] == 'tool'] == ['running','finished']
    answer = ''.join(e['text'] for e in stream if e['type'] == 'token')
    assert 'Wireless headphones' in answer and 'shipped' in answer
    assert [e['sequence'] for e in stream] == list(range(1,len(stream)+1))
    assert events(c,rid,stream[3]['sequence']) == stream[4:]
    messages = c.get(f'/api/conversations/{cid}').json()['messages']
    assert len(messages) == 2 and messages[-1]['content'] == answer
    assert messages[-1]['status'] == 'complete'

def test_idempotency_and_conflict(signed_in):
    c=signed_in; cid=conversation(c); key=str(uuid4())
    a=start(c,cid,request_id=key); b=start(c,cid,request_id=key)
    assert a.status_code == b.status_code == 202
    assert a.json()['run_id'] == b.json()['run_id']
    assert start(c,cid,prompt='different',request_id=key).status_code == 409
    events(c,a.json()['run_id'])
    assert len(c.get(f'/api/conversations/{cid}').json()['messages']) == 2

def test_order_and_conversation_isolation(signed_in):
    c=signed_in; cid=conversation(c); rid=start(c,cid).json()['run_id']; events(c,rid)
    with Session.begin() as db:
        other=User(email='other@example.com',password_hash=hash_password('different-password'))
        db.add(other); db.flush(); other_id=other.id
    assert 'error' in execute_tool('get_order_status', {'order_id':'TS-1001'},other_id)
    assert 'error' in execute_tool('get_order_status', {'order_id':'TS-1001','user_id':'spoof'},other_id)
    assert 'error' in execute_tool('run_shell', {},other_id)
    c.cookies.set('harness_session',make_token(other_id),domain='testserver.local',path='/')
    assert c.get('/api/conversations').json() == []
    assert c.get(f'/api/conversations/{cid}').status_code == 404
    assert c.get(f'/api/runs/{rid}/events').status_code == 404
    assert c.post(f'/api/runs/{rid}/cancel').status_code == 404

class ScriptedHarness:
    def __init__(self, script): self.script=script; self.calls=[]
    def invoke(self, session, actor, messages):
        self.calls.append((session,actor,messages))
        return FakeStream(self.script)

@pytest.mark.parametrize('ending',[{'internalServerException':{'message':'private error'}},
                                  {'messageStop':{'stopReason':'max_tokens'}}])
def test_failure_preserves_partial_and_rotates_session(signed_in,ending):
    c=signed_in; cid=conversation(c)
    with Session() as db: old=db.get(Conversation,cid).session_id
    harness=ScriptedHarness([{'messageStart':{'role':'assistant'}},
       {'contentBlockDelta':{'contentBlockIndex':0,'delta':{'text':'Partial answer'}}},ending])
    app.state.runner.harness=harness
    stream=events(c,start(c,cid).json()['run_id'])
    assert stream[-1]['type']=='error'
    assert 'private error' not in json.dumps(stream)
    with Session() as db:
        conv=db.get(Conversation,cid)
        assert conv.fresh_session and conv.session_id != old
        message=db.scalar(select(Message).where(Message.role=='assistant'))
        assert message.content=='Partial answer' and message.status=='error'


@pytest.mark.parametrize('error', [
    NoCredentialsError(),
    PartialCredentialsError(provider='private-provider', cred_var='private-variable'),
])
def test_missing_credentials_explains_failure_and_allows_retry(
    signed_in: TestClient, monkeypatch: MonkeyPatch, error: Exception,
) -> None:
    cid = conversation(signed_in)
    with Session() as db:
        old_session = db.get(Conversation, cid).session_id

    def fail_invoke(session_id: str, actor_id: str, messages: list[dict]) -> None:
        raise error

    with monkeypatch.context() as patch:
        patch.setattr(app.state.runner.harness, 'invoke', fail_invoke)
        rid = start(signed_in, cid).json()['run_id']
        stream = events(signed_in, rid)

    assert stream[-1]['type'] == 'error'
    assert 'backend credentials are missing or incomplete' in stream[-1]['message']
    assert 'private-provider' not in json.dumps(stream)
    assert 'private-variable' not in json.dumps(stream)
    assert events(signed_in, rid) == stream
    with Session() as db:
        conv = db.get(Conversation, cid)
        assert conv.fresh_session and conv.session_id != old_session
        assert db.get(Run, rid).status == 'error'
        assert db.scalar(select(Message).where(Message.role == 'assistant')) is None
    assert events(signed_in, start(signed_in, cid).json()['run_id'])[-1]['type'] == 'done'

def test_no_reasoning_forwarded(signed_in):
    c=signed_in; cid=conversation(c)
    app.state.runner.harness=ScriptedHarness([
      {'messageStart':{'role':'assistant'}},
      {'contentBlockDelta':{'contentBlockIndex':0,'delta':{'reasoningContent':{'text':'private reasoning'}}}},
      {'contentBlockDelta':{'contentBlockIndex':1,'delta':{'text':'Public answer'}}},
      {'messageStop':{'stopReason':'end_turn'}}])
    stream=events(c,start(c,cid).json()['run_id'])
    assert stream[-1]['type']=='done'
    assert 'Public answer' in json.dumps(stream) and 'private reasoning' not in json.dumps(stream)

def test_capacity_and_cancellation(signed_in):
    c=signed_in; cid=conversation(c); runner=app.state.runner
    for _ in range(4): assert runner.slots.acquire(blocking=False)
    assert start(c,cid).status_code == 429
    for _ in range(4): runner.slots.release()
    runner.harness=ScriptedHarness([{'messageStart':{'role':'assistant'}}]*30 + [{'messageStop':{'stopReason':'end_turn'}}])
    rid=start(c,cid).json()['run_id']
    assert start(c,cid).status_code == 409
    assert c.post(f'/api/runs/{rid}/cancel').status_code == 200
    assert events(c,rid)[-1]['type']=='cancelled'

def test_idle_session_restores_recent_context(signed_in):
    c=signed_in; cid=conversation(c); events(c,start(c,cid).json()['run_id'])
    with Session.begin() as db:
        conv=db.get(Conversation,cid); old=conv.session_id; conv.updated_at=time.time()-1000
    harness=ScriptedHarness([{'messageStart':{'role':'assistant'}},{'messageStop':{'stopReason':'end_turn'}}])
    app.state.runner.harness=harness
    events(c,start(c,cid,prompt='What did you find?').json()['run_id'])
    session,actor,messages=harness.calls[0]
    assert session != old and actor
    assert [m['role'] for m in messages] == ['user','assistant','user']
    assert messages[-1]['content'][0]['text']=='What did you find?'

def test_inline_handoff_does_not_skip_across_server_tool(signed_in):
    c=signed_in; cid=conversation(c)
    class MixedHarness:
        def __init__(self): self.calls=[]
        def invoke(self,session,actor,messages):
            self.calls.append(messages)
            if len(self.calls)>1:
                return FakeStream([{'messageStart':{'role':'assistant'}}, {'contentBlockDelta':{'contentBlockIndex':0,'delta':{'text':'The order lookup completed.'}}}, {'messageStop':{'stopReason':'end_turn'}}])
            script=[{'messageStart':{'role':'assistant'}}]
            for i,kind in enumerate(['tool_use','mcp_tool_use','tool_use']):
                script += [
                    {'contentBlockStart':{'contentBlockIndex':i,'start':{'toolUse':{
                        'name':'get_order_status' if kind=='tool_use' else 'remote_check',
                        'toolUseId':f'call-{i}','type':kind}}}},
                    {'contentBlockDelta':{'contentBlockIndex':i,'delta':{'toolUse':{'input':'{"order_id":"TS-1001"}'}}}},
                    {'contentBlockStop':{'contentBlockIndex':i}}]
            return FakeStream(script+[{'messageStop':{'stopReason':'tool_use'}}])
    harness=MixedHarness(); app.state.runner.harness=harness
    assert events(c,start(c,cid).json()['run_id'])[-1]['type']=='done'
    results=harness.calls[1][0]['content']
    assert len(results)==1 and results[0]['toolResult']['toolUseId']=='call-0'
