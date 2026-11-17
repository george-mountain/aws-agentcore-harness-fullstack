import json
from uuid import uuid4
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
from pytest import mark
from urllib3.exceptions import ReadTimeoutError as HTTPReadTimeoutError
from app.db import Conversation, Session
from app.harness import FakeStream
from app.main import app


def collect_run(client: TestClient) -> tuple[str, list[dict]]:
    conversation = client.post('/api/conversations').json()['id']
    run = client.post(f'/api/conversations/{conversation}/runs', json={'message': 'Analyze this repository', 'request_id': str(uuid4())}).json()['run_id']
    events = client.get(f'/api/runs/{run}/events').text.splitlines()
    return conversation, [json.loads(event) for event in events if event]


@mark.parametrize('stop', ['malformed_model_output', 'max_iterations_exceeded', 'end_turn', 'timeout_exceeded'])
def test_answer_recovery_preserves_evidence_without_replaying_tools(signed_in: TestClient, stop: str) -> None:
    class Harness:
        def __init__(self) -> None:
            self.invocations = 0
            self.recoveries = 0

        def invoke(self, session_id: str, actor_id: str, messages: list[dict]) -> FakeStream:
            self.invocations += 1
            self.session_id = session_id
            return FakeStream([
                {'messageStart': {'role': 'assistant'}},
                {'contentBlockStart': {'contentBlockIndex': 0, 'start': {'toolUse': {'toolUseId': 'read-1', 'name': 'read'}}}},
                {'contentBlockStop': {'contentBlockIndex': 0}},
                {'messageStart': {'role': 'user'}},
                {'contentBlockStart': {'contentBlockIndex': 0, 'start': {'toolResult': {'toolUseId': 'read-1', 'status': 'success'}}}},
                {'contentBlockDelta': {'contentBlockIndex': 0, 'delta': {'toolResult': [{'text': 'Evidence: Django application.'}]}}},
                {'contentBlockStop': {'contentBlockIndex': 0}},
                {'messageStop': {'stopReason': stop}},
            ])

        def recover(self, actor_id: str, context: dict, timeout_seconds: int) -> FakeStream:
            self.recoveries += 1
            assert context['current_request'] == 'Analyze this repository'
            assert context['completed_tool_results'][0]['content'] == 'Evidence: Django application.'
            assert 0 < timeout_seconds <= 90
            return FakeStream([
                {'messageStart': {'role': 'assistant'}},
                {'contentBlockDelta': {'contentBlockIndex': 0, 'delta': {'text': 'This is a Django application. Tests were not run.'}}},
                {'messageStop': {'stopReason': 'end_turn'}},
            ])

    harness = Harness()
    app.state.runner.harness = harness
    conversation, events = collect_run(signed_in)
    assert events[-1]['type'] == 'done'
    assert harness.invocations == harness.recoveries == 1
    answer = ''.join(event['text'] for event in events if event['type'] == 'token')
    assert 'original execution stopped' in answer
    assert 'Tests were not run.' in answer
    assert 'Evidence:' not in json.dumps(events)
    with Session() as db:
        saved = db.get(Conversation, conversation)
        assert saved.fresh_session and saved.session_id != harness.session_id


def test_context_recovery_is_bounded_when_recovery_also_fails(signed_in: TestClient) -> None:
    class Harness:
        recoveries = 0

        def invoke(self, session_id: str, actor_id: str, messages: list[dict]) -> None:
            raise ClientError({'Error': {'Code': 'runtimeClientError', 'Message': 'A conversation must start with a user message. private details'}}, 'InvokeHarness')

        def recover(self, actor_id: str, context: dict, timeout_seconds: int) -> None:
            self.recoveries += 1
            raise ClientError({'Error': {'Code': 'ServiceUnavailableException', 'Message': 'private details'}}, 'InvokeHarness')

    harness = Harness()
    app.state.runner.harness = harness
    _, events = collect_run(signed_in)
    assert events[-1]['type'] == 'error'
    assert 'truncated conversation context' in events[-1]['message']
    assert 'private details' not in json.dumps(events)
    assert harness.recoveries == 1


def test_hook_stop_is_not_bypassed_by_recovery(signed_in: TestClient) -> None:
    class Harness:
        def invoke(self, session_id: str, actor_id: str, messages: list[dict]) -> FakeStream:
            return FakeStream([{'messageStop': {'stopReason': 'hook_stopped'}}])

        def recover(self, actor_id: str, context: dict, timeout_seconds: int) -> None:
            raise AssertionError('Policy stop must not trigger recovery')

    app.state.runner.harness = Harness()
    _, events = collect_run(signed_in)
    assert events[-1]['type'] == 'error'
    assert 'lifecycle hook' in events[-1]['message']
    assert not any(event.get('message', '').startswith('The agent stopped. Preparing') for event in events)


def test_raw_http_timeout_reports_a_safe_actionable_error(signed_in: TestClient) -> None:
    class Harness:
        def invoke(self, session_id: str, actor_id: str, messages: list[dict]) -> None:
            raise HTTPReadTimeoutError(None, None, 'private endpoint detail')

    app.state.runner.harness = Harness()
    _, events = collect_run(signed_in)
    assert events[-1]['type'] == 'error'
    assert 'execution deadline' in events[-1]['message']
    assert 'private endpoint' not in json.dumps(events)
