import json
from datetime import datetime, timezone
from uuid import uuid4
from fastapi.testclient import TestClient
from botocore.exceptions import ClientError
from pytest import MonkeyPatch
from pytest import mark
from app.harness import FakeStream
from app.main import app
from app.tools import execute_tool


def run_events(client: TestClient, conversation_id: str, prompt: str) -> list[dict]:
    response = client.post(f'/api/conversations/{conversation_id}/runs', json={'message': prompt, 'request_id': str(uuid4())})
    assert response.status_code == 202
    stream = client.get(f"/api/runs/{response.json()['run_id']}/events")
    return [json.loads(line) for line in stream.text.splitlines() if line]


def test_clock_returns_real_time_and_validates_zone() -> None:
    result = execute_tool('get_current_time', {'timezone': 'UTC'}, 'test-user')
    now = datetime.fromisoformat(result['datetime'])
    assert abs((datetime.now(timezone.utc) - now).total_seconds()) < 5
    assert result['date'] == now.date().isoformat()
    assert 'error' in execute_tool('get_current_time', {'timezone': '../../etc/passwd'}, 'test-user')
    assert 'error' in execute_tool('get_current_time', {'timezone': 'Invalid/Zone'}, 'test-user')
    assert 'error' in execute_tool('get_current_time', {'user_id': 'other'}, 'test-user')


def test_capabilities_require_authentication_and_describe_demo(client: TestClient, signed_in: TestClient) -> None:
    config = signed_in.get('/api/capabilities').json()
    assert config['mode'] == 'mock'
    assert not config['configured']
    assert {item['id'] for item in config['capabilities']} == {'orders', 'time'}
    signed_in.post('/api/auth/logout')
    assert client.get('/api/capabilities').status_code == 401


def test_clock_handoff_and_reopened_activity(signed_in: TestClient) -> None:
    cid = signed_in.post('/api/conversations').json()['id']
    events = run_events(signed_in, cid, 'What time is it in Tokyo?')
    assert events[-1]['type'] == 'done'
    assert [event['name'] for event in events if event['type'] == 'tool'] == ['get_current_time', 'get_current_time']
    saved = signed_in.get(f'/api/conversations/{cid}').json()['last_run']
    assert saved['status'] == 'done'
    expected = [{key: value for key, value in event.items() if key != 'sequence'} for event in events if event['type'] == 'tool']
    assert [event for event in saved['events'] if event['type'] == 'tool'] == expected
    assert all(event['type'] != 'token' for event in saved['events'])


@mark.parametrize('kind', ['mcp_tool_use', 'server_tool_use', 'tool_use'])
@mark.parametrize('result_status', ['success', 'error'])
def test_remote_tool_activity_hides_raw_results(signed_in: TestClient, kind: str, result_status: str) -> None:
    class RemoteHarness:
        def invoke(self, session_id: str, actor_id: str, messages: list[dict]) -> FakeStream:
            return FakeStream([
                {'messageStart': {'role': 'assistant'}},
                {'contentBlockDelta': {'contentBlockIndex': 0, 'delta': {'text': 'Checking sources.'}}},
                {'contentBlockStart': {'contentBlockIndex': 1, 'start': {'toolUse': {'name': 'search', 'toolUseId': 'search-1', 'type': kind, 'serverName': 'research'}}}},
                {'contentBlockDelta': {'contentBlockIndex': 1, 'delta': {'toolUse': {'input': 'private arguments'}}}},
                {'contentBlockStop': {'contentBlockIndex': 1}},
                {'messageStop': {'stopReason': 'tool_use'}},
                {'messageStart': {'role': 'user'}},
                {'contentBlockStart': {'contentBlockIndex': 0, 'start': {'toolResult': {'toolUseId': 'search-1', 'status': result_status}}}},
                {'contentBlockDelta': {'contentBlockIndex': 0, 'delta': {'text': 'private result'}}},
                {'contentBlockStop': {'contentBlockIndex': 0}},
                {'messageStart': {'role': 'assistant'}},
                {'contentBlockDelta': {'contentBlockIndex': 0, 'delta': {'text': 'Public summary.'}}},
                {'messageStop': {'stopReason': 'end_turn'}},
                {'hookEvent': {'name': 'audit', 'type': 'after_invocation', 'decision': 'allow', 'reason': 'private hook context'}},
            ])

    cid = signed_in.post('/api/conversations').json()['id']
    app.state.runner.harness = RemoteHarness()
    events = run_events(signed_in, cid, 'Research a topic')
    assert events[-1]['type'] == 'done'
    activity = [event for event in events if event['type'] == 'tool']
    assert [event['state'] for event in activity] == ['requested', 'finished' if result_status == 'success' else 'error']
    assert activity[0]['source'] == 'mcp'
    assert 'private' not in json.dumps(events)
    assert ''.join(event['text'] for event in events if event['type'] == 'token') == 'Checking sources.\n\nPublic summary.'
    assert any(event['type'] == 'hook' for event in events)


@mark.parametrize('code, expected', [
    ('ExpiredTokenException', 'credentials have expired'),
    ('AccessDeniedException', 'AWS denied'),
    ('ThrottlingException', 'limiting requests'),
    ('validationException', 'rejected the Harness configuration'),
])
def test_aws_failure_messages_are_actionable_and_private(signed_in: TestClient, monkeypatch: MonkeyPatch, code: str, expected: str) -> None:
    def invoke(session_id: str, actor_id: str, messages: list[dict]) -> None:
        raise ClientError({'Error': {'Code': code, 'Message': 'private resource details'}}, 'InvokeHarness')

    monkeypatch.setattr(app.state.runner.harness, 'invoke', invoke)
    cid = signed_in.post('/api/conversations').json()['id']
    events = run_events(signed_in, cid, 'Hello')
    assert events[-1]['type'] == 'error'
    assert expected in events[-1]['message']
    assert 'private resource details' not in json.dumps(events)


def test_hook_stop_never_executes_pending_inline_tool(signed_in: TestClient, monkeypatch: MonkeyPatch) -> None:
    class BlockedHarness:
        def invoke(self, session_id: str, actor_id: str, messages: list[dict]) -> FakeStream:
            return FakeStream([
                {'messageStart': {'role': 'assistant'}},
                {'contentBlockStart': {'contentBlockIndex': 0, 'start': {'toolUse': {'name': 'get_order_status', 'toolUseId': 'blocked'}}}},
                {'contentBlockDelta': {'contentBlockIndex': 0, 'delta': {'toolUse': {'input': '{"order_id":"TS-1001"}'}}}},
                {'contentBlockStop': {'contentBlockIndex': 0}},
                {'hookEvent': {'name': 'validation', 'type': 'before_tool_call', 'decision': 'deny'}},
                {'messageStop': {'stopReason': 'hook_stopped'}},
            ])

    def forbidden(name: str, arguments: dict, owner: str) -> dict:
        raise AssertionError('A blocked tool must never execute')

    monkeypatch.setattr('app.runner.execute_tool', forbidden)
    app.state.runner.harness = BlockedHarness()
    cid = signed_in.post('/api/conversations').json()['id']
    events = run_events(signed_in, cid, 'Check TS-1001')
    assert events[-1]['type'] == 'error'
    assert 'lifecycle hook stopped' in events[-1]['message']
    assert not any(event['type'] == 'tool' for event in events)
