import json
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from fastapi.testclient import TestClient
from pytest import mark
from app.harness import AwsHarness, FakeStream
from app.main import app
from app.tool_outcomes import tool_failure


def test_aws_receives_remaining_budget() -> None:
    adapter = AwsHarness.__new__(AwsHarness)
    adapter.config = SimpleNamespace(harness_arn='test', harness_qualifier='DEFAULT')
    with patch.object(adapter, 'client', create=True) as client:
        client.invoke_harness.return_value = {'stream': 'events'}
        assert adapter.invoke_with_budget('session', 'owner', [{'role': 'user', 'content': [{'text': 'hello'}]}], 123) == 'events'
        assert client.invoke_harness.call_args.kwargs['timeoutSeconds'] == 123


def test_failed_command_is_not_reported_as_finished(signed_in: TestClient) -> None:
    class Harness:
        def invoke_with_budget(self, session: str, actor: str, messages: list[dict], timeout_seconds: int) -> FakeStream:
            assert 0 < timeout_seconds <= 837
            return FakeStream([
                {'messageStart': {'role': 'assistant'}},
                {'contentBlockStart': {'contentBlockIndex': 0, 'start': {'toolUse': {'toolUseId': 'shell-1', 'name': 'shell'}}}},
                {'contentBlockStop': {'contentBlockIndex': 0}},
                {'messageStart': {'role': 'user'}},
                {'contentBlockStart': {'contentBlockIndex': 0, 'start': {'toolResult': {'toolUseId': 'shell-1', 'status': 'success'}}}},
                {'contentBlockDelta': {'contentBlockIndex': 0, 'delta': {'toolResult': [{'text': json.dumps({'stdout': '', 'stderr': 'private path is missing', 'exit_code': 2})}]}}},
                {'contentBlockStop': {'contentBlockIndex': 0}},
                {'messageStop': {'stopReason': 'timeout_exceeded'}},
            ])

    app.state.runner.harness = Harness()
    cid = signed_in.post('/api/conversations').json()['id']
    rid = signed_in.post(f'/api/conversations/{cid}/runs', json={'message': 'Build an app', 'request_id': str(uuid4())}).json()['run_id']
    events = [json.loads(line) for line in signed_in.get(f'/api/runs/{rid}/events').text.splitlines()]
    finished = [event for event in events if event['type'] == 'tool'][-1]
    assert finished['state'] == 'error'
    assert finished['message'] == 'Command exited with status 2.'
    assert 'private path' not in json.dumps(events)
    answer = ''.join(event.get('text', '') for event in events)
    assert 'Command exited with status 2.' in answer
    assert events[-1]['type'] == 'error'


def test_tool_failure_only_uses_explicit_execution_signals() -> None:
    assert tool_failure('success', '{"exit_code":0,"stdout":"error handling example"}') is None
    assert tool_failure('success', '{"returncode":1}') == 'Command exited with status 1.'
    assert tool_failure('success', '{"isError":true}') == 'The tool reported an execution error.'
    assert tool_failure('error', 'FileNotFoundError /private/path') == 'File not found in this tool’s workspace.'
    assert tool_failure('error', 'private details') == 'The tool could not complete this operation.'
    assert tool_failure('error', 'The path private/file is not absolute') == 'File tools require an absolute workspace path.'


@mark.parametrize(('reason', 'expected'), [
    ('max_tokens', 'per-response token limit'),
    ('max_output_tokens_exceeded', 'total output-token budget'),
    ('max_iterations_exceeded', 'tool-step limit'),
    ('model_context_window_exceeded', 'model context window'),
])
def test_execution_limits_have_specific_errors(signed_in: TestClient, reason: str, expected: str) -> None:
    class Harness:
        def invoke(self, session: str, actor: str, messages: list[dict]) -> FakeStream:
            return FakeStream([{'messageStop': {'stopReason': reason}}])

    app.state.runner.harness = Harness()
    cid = signed_in.post('/api/conversations').json()['id']
    rid = signed_in.post(f'/api/conversations/{cid}/runs', json={'message': 'Build an app', 'request_id': str(uuid4())}).json()['run_id']
    events = [json.loads(line) for line in signed_in.get(f'/api/runs/{rid}/events').text.splitlines()]
    assert events[-1]['type'] == 'error'
    assert expected in events[-1]['message']


@mark.parametrize('name', ['write', 'shell', 'code_interpreter'])
def test_unknown_write_outcome_does_not_trigger_answer_recovery(signed_in: TestClient, name: str) -> None:
    class Harness:
        def invoke(self, session: str, actor: str, messages: list[dict]) -> FakeStream:
            return FakeStream([
                {'messageStart': {'role': 'assistant'}},
                {'contentBlockStart': {'contentBlockIndex': 0, 'start': {'toolUse': {'toolUseId': 'pending-1', 'name': name}}}},
                {'messageStop': {'stopReason': 'timeout_exceeded'}},
            ])

        def recover(self, actor_id: str, context: dict, timeout_seconds: int) -> FakeStream:
            raise AssertionError('An unconfirmed write must not become an answer-only success')

    app.state.runner.harness = Harness()
    cid = signed_in.post('/api/conversations').json()['id']
    rid = signed_in.post(f'/api/conversations/{cid}/runs', json={'message': 'Build an app', 'request_id': str(uuid4())}).json()['run_id']
    events = [json.loads(line) for line in signed_in.get(f'/api/runs/{rid}/events').text.splitlines()]
    assert events[-1]['type'] == 'error'
    assert 'did not establish a completed, tested deliverable' in ''.join(event.get('text', '') for event in events)
    assert not any(event.get('state') == 'finished' for event in events)
