from types import SimpleNamespace
from unittest.mock import patch
import boto3
from botocore.stub import Stubber
from app.harness import AwsHarness


def test_recovery_uses_a_fresh_tool_free_session() -> None:
    config = SimpleNamespace(harness_arn='test-harness', harness_qualifier='DEFAULT')
    adapter = AwsHarness.__new__(AwsHarness)
    adapter.config = config
    with patch.object(adapter, 'client', create=True) as client:
        client.invoke_harness.return_value = {'stream': 'test-stream'}
        context = {'current_request': 'Summarize completed work'}
        assert adapter.recover('user-123', context, 60).source == 'test-stream'
        first = client.invoke_harness.call_args.kwargs
        adapter.recover('user-123', context, 60)
        second = client.invoke_harness.call_args.kwargs
    assert first['runtimeSessionId'] != second['runtimeSessionId']
    assert first['tools'] == [] and first['skills'] == []
    assert first['allowedTools'] == ['__no_tools__']
    assert first['maxIterations'] == 1
    assert first['messages'][0]['role'] == 'user'
    assert first['actorId'] == 'user-123'

def test_sdk_accepts_actual_invoke_harness_contract():
    # Stubber uses the pinned AWS service model for request AND response validation.
    client=boto3.client('bedrock-agentcore',region_name='us-east-1',
                        aws_access_key_id='testing',aws_secret_access_key='testing')
    arn='arn:aws:bedrock-agentcore:us-east-1:123456789012:harness/example-1234567890'
    config=SimpleNamespace(aws_region='us-east-1',max_concurrent_runs=4,
                           harness_arn=arn,harness_qualifier='DEFAULT',run_timeout_seconds=300)
    messages=[{'role':'user','content':[{'text':'Hello'}]}]
    with patch('app.harness.boto3.client',return_value=client):
        adapter=AwsHarness(config)
    expected=dict(harnessArn=arn,qualifier='DEFAULT',runtimeSessionId='a'*36,
                  actorId='user-123',messages=messages,timeoutSeconds=240)
    with Stubber(client) as stub:
        stub.add_response('invoke_harness',{'stream':{'messageStop':{'stopReason':'end_turn'}}},expected)
        stream = adapter.invoke('a'*36,'user-123',messages)
        assert stream == {'messageStop':{'stopReason':'end_turn'}}
        stub.assert_no_pending_responses()
