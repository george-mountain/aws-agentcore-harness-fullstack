import json
import logging
import re
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from botocore.exceptions import ClientError, NoCredentialsError, PartialCredentialsError, ReadTimeoutError
from sqlalchemy import select
from urllib3.exceptions import ReadTimeoutError as HTTPReadTimeoutError
from .config import settings
from .db import Session, Conversation, Event, Message, Run, uid
from .tools import INLINE_TOOLS, execute_tool
from .public_text import PublicTextStream
from .attachments import AttachmentError, attachment_context
from .tool_outcomes import tool_failure
from .stream import DeadlineStream, StreamDeadlineExceeded

log = logging.getLogger(__name__)
TERMINAL = {'done', 'error', 'cancelled', 'interrupted'}
STOP_FAILURES = {
    'max_tokens': 'The model reached its per-response token limit before finishing. Any captured files are saved; continue with a smaller implementation step.',
    'max_output_tokens_exceeded': 'The agent exhausted its total output-token budget across model calls. Any captured files are saved; continue with a smaller implementation step.',
    'max_iterations': 'The agent reached its tool-step limit before completing the request. Any captured files are saved; continue with a smaller implementation step.',
    'max_iterations_exceeded': 'The agent reached its tool-step limit before completing the request. Any captured files are saved; continue with a smaller implementation step.',
    'model_context_window_exceeded': 'The conversation exceeded the model context window. Start a new conversation with a smaller, focused request.',
}


class Cancelled(Exception):
    pass


class HarnessRunError(RuntimeError):
    """A run failure with a message safe to show in the application."""


class RecoverableRunError(HarnessRunError):
    """A model or context failure eligible for one answer-only recovery."""


class Runner:
    """Single backend process. Durable events enable browser reconnects, not worker recovery."""
    def __init__(self, harness):
        self.harness = harness
        self.pool = ThreadPoolExecutor(max_workers=settings().max_concurrent_runs, thread_name_prefix='agent')
        self.slots = threading.BoundedSemaphore(settings().max_concurrent_runs)

    def submit(self, run_id):
        # The caller reserves a slot before creating a run.
        self.pool.submit(self.execute, run_id)

    def close(self):
        self.pool.shutdown(wait=True)

    def execute(self, run_id: str) -> None:
        output = []
        seq = 0
        started = time.monotonic()
        stream = None
        remote_calls = {}
        evidence = deque(maxlen=8)
        recovery_reason = None
        recovery_attempted = False
        request_context = []
        workspace_changed = False
        tool_failures = []

        def emit(kind, **data):
            nonlocal seq
            seq += 1
            with Session.begin() as db:
                db.add(Event(run_id=run_id, sequence=seq,
                             payload=json.dumps({'type': kind, **data})))

        def check():
            with Session() as db:
                run = db.get(Run, run_id)
                if run.cancel_requested:
                    raise Cancelled()
            if time.monotonic() - started > settings().run_timeout_seconds:
                raise TimeoutError('Application run deadline exceeded')

        def emit_text(text: str) -> None:
            if not text or (not output and not text.strip()):
                return
            output.append(text)
            if sum(map(len, output)) > 120000:
                raise RuntimeError('Output size limit exceeded')
            emit('token', text=text)

        status = 'error'
        failure_message = 'Run stopped. Any partial answer is saved; start a new turn to continue.'
        try:
            with Session.begin() as db:
                run = db.get(Run, run_id)
                conv = db.get(Conversation, run.conversation_id)
                session_id, actor_id, owner = conv.session_id, conv.user_id, conv.user_id
                if conv.fresh_session:
                    history = db.scalars(select(Message).where(
                        Message.conversation_id == conv.id, Message.status == 'complete'
                    ).order_by(Message.id.desc()).limit(20)).all()
                    messages = [{'role': m.role, 'content': [{'text': m.content}]} for m in reversed(history)]
                    # Bound restored context; do not replay an unlimited transcript.
                    while len(messages) > 1 and sum(len(m['content'][0]['text']) for m in messages) > 24000:
                        messages.pop(0)
                    while len(messages) > 1 and messages[0]['role'] != 'user':
                        messages.pop(0)
                else:
                    messages = [{'role': 'user', 'content': [{'text': run.prompt}]}]
                conv.fresh_session = False
            context = attachment_context(conv.id, run_id, run.prompt, messages, settings(), emit, check)
            if context:
                messages[-1]['content'][0]['text'] += context
            request_context = messages.copy()
            emit('status', message='Connecting to the agent...')
            for _ in range(settings().max_handoffs + 1):
                check()
                reserve = min(60, settings().run_timeout_seconds // 4)
                budget = max(1, settings().run_timeout_seconds - reserve - (time.monotonic() - started))
                if hasattr(self.harness, 'invoke_with_budget'):
                    source = self.harness.invoke_with_budget(session_id, actor_id, messages, max(1, int(budget) - 3))
                else:
                    source = self.harness.invoke(session_id, actor_id, messages)
                stream = DeadlineStream(source, budget, check)
                role, last_reason = None, None
                public_text = PublicTextStream(emit_text)
                calls, pending, result_blocks, result_text = {}, [], {}, {}
                for event in stream:
                    check()
                    if 'messageStart' in event:
                        public_text.close()
                        public_text = PublicTextStream(emit_text)
                        role = event['messageStart']['role']
                        if role == 'assistant' and output and not output[-1].endswith('\n\n'):
                            output.append('\n\n')
                            emit('token', text='\n\n')
                        calls = {}
                        pending = []
                        result_blocks = {}
                        result_text = {}
                    elif 'contentBlockStart' in event:
                        block = event['contentBlockStart']
                        tool = block.get('start', {}).get('toolUse')
                        if tool:
                            calls[block['contentBlockIndex']] = {**tool, 'arguments': ''}
                            if tool['name'] not in INLINE_TOOLS:
                                if tool['name'] in {'write', 'edit', 'shell', 'code_interpreter'}:
                                    workspace_changed = True
                                remote_calls[tool['toolUseId']] = tool
                                emit('tool', name=tool['name'], state='requested',
                                     tool_use_id=tool['toolUseId'],
                                     source='mcp' if tool.get('type') == 'mcp_tool_use' or tool.get('serverName') else 'managed',
                                     server=tool.get('serverName'))
                        result = block.get('start', {}).get('toolResult')
                        if result:
                            result_blocks[block['contentBlockIndex']] = result
                            result_text[block['contentBlockIndex']] = ''
                    elif 'contentBlockDelta' in event:
                        block = event['contentBlockDelta']
                        delta = block.get('delta', {})
                        if role == 'assistant' and 'text' in delta:
                            public_text.feed(delta['text'])
                        if 'toolResult' in delta and block['contentBlockIndex'] in result_text:
                            index = block['contentBlockIndex']
                            for content in delta['toolResult']:
                                text = content.get('text') or json.dumps(content.get('json', {}))
                                result_text[index] = (result_text[index] + text)[:6000]
                        if 'toolUse' in delta and block['contentBlockIndex'] in calls:
                            call = calls[block['contentBlockIndex']]
                            if call['name'] in INLINE_TOOLS:
                                call['arguments'] += delta['toolUse'].get('input', '')
                            if len(call['arguments']) > 16000:
                                raise RuntimeError('Tool arguments exceed limit')
                    elif 'contentBlockStop' in event:
                        index = event['contentBlockStop']['contentBlockIndex']
                        if index in calls:
                            pending.append(calls[index])
                        if index in result_blocks:
                            result = result_blocks[index]
                            tool = remote_calls.pop(result['toolUseId'], None)
                            if tool:
                                failure = tool_failure(result.get('status', 'success'), result_text.get(index, ''))
                                if failure:
                                    tool_failures.append(f"{tool['name']}: {failure}")
                                evidence.append({'name': tool['name'], 'status': 'error' if failure else 'success', 'content': result_text.get(index, '')})
                                emit('tool', name=tool['name'], state='error' if failure else 'finished', message=failure,
                                     tool_use_id=result['toolUseId'],
                                     source='mcp' if tool.get('type') == 'mcp_tool_use' or tool.get('serverName') else 'managed',
                                     server=tool.get('serverName'))
                    elif 'messageStop' in event:
                        public_text.close()
                        last_reason = event['messageStop']['stopReason']
                    elif 'metadata' in event:
                        # Metrics only: no hidden reasoning or raw tool results forwarded.
                        emit('usage', usage=event['metadata'].get('usage', {}))
                    elif 'hookEvent' in event:
                        hook = event['hookEvent']
                        emit('hook', name=hook['name'], stage=hook['type'], decision=hook.get('decision'))
                    elif any(k in event for k in ('runtimeClientError', 'internalServerException', 'validationException')):
                        log.error('Harness service error; run_id=%s event=%s', run_id, event)
                        raise RuntimeError('AWS returned an error event')
                stream.close()
                stream = None
                check()
                if last_reason == 'end_turn':
                    if not ''.join(output).strip():
                        raise RecoverableRunError('The model finished without a visible answer.')
                    status = 'done'
                    break
                if last_reason in STOP_FAILURES:
                    log.warning('Harness execution limit; run_id=%s stop_reason=%s', run_id, last_reason)
                    raise RecoverableRunError(STOP_FAILURES[last_reason])
                if last_reason in ('malformed_model_output', 'malformed_tool_use', 'partial_turn'):
                    raise RecoverableRunError('The model returned an incomplete or malformed response.')
                if last_reason == 'hook_stopped':
                    raise HarnessRunError('A Harness lifecycle hook stopped this response. Any partial answer is saved.')
                if last_reason == 'timeout_exceeded':
                    raise RecoverableRunError('The agent reached its execution time limit before completing the response.')
                if last_reason != 'tool_use' or not pending:
                    raise RuntimeError(f'Agent stopped: {last_reason}')
                # Only return adjacent client-executed calls at this handoff.
                # A server/MCP tool between inline calls is an AWS continuation boundary.
                handoff = []
                for call in pending:
                    if call['name'] not in INLINE_TOOLS:
                        if handoff:
                            break
                        continue
                    handoff.append(call)
                if not handoff:
                    raise RuntimeError('No pending inline function at handoff')
                results = []
                for call in handoff:
                    check()
                    emit('tool', name=call['name'], state='running', source='backend', tool_use_id=call['toolUseId'])
                    try:
                        arguments = json.loads(call['arguments'] or '{}')
                        result = execute_tool(call['name'], arguments, owner)
                    except (ValueError, TypeError):
                        result = {'error': 'Invalid JSON tool arguments.'}
                    results.append({'toolResult': {'toolUseId': call['toolUseId'],
                        'content': [{'text': json.dumps(result)}], 'status': 'error' if 'error' in result else 'success'}})
                    evidence.append({'name': call['name'], 'status': 'error' if 'error' in result else 'success', 'content': json.dumps(result)[:6000]})
                    emit('tool', name=call['name'], state='error' if 'error' in result else 'finished', source='backend', tool_use_id=call['toolUseId'])
                messages = [{'role': 'user', 'content': results}]
            else:
                raise RuntimeError('Maximum application handoffs reached')
        except Cancelled:
            status = 'cancelled'
        except RecoverableRunError as exc:
            log.warning('Recoverable Harness failure; run_id=%s reason=%s', run_id, exc)
            recovery_reason = failure_message = str(exc)
            status = 'error'
        except (HarnessRunError, AttachmentError) as exc:
            log.warning('Harness run stopped; run_id=%s message=%s', run_id, exc)
            failure_message = str(exc)
            status = 'error'
        except (NoCredentialsError, PartialCredentialsError):
            log.exception('AWS credentials unavailable; run_id=%s', run_id)
            failure_message = (
                'The assistant cannot connect to AWS because backend credentials are missing or incomplete. '
                'Ask the application administrator to configure AWS credentials, then send a new message.'
            )
            status = 'error'
        except (StreamDeadlineExceeded, ReadTimeoutError, HTTPReadTimeoutError):
            log.exception('Harness stream stopped responding; run_id=%s', run_id)
            recovery_reason = failure_message = 'The agent reached its execution deadline or the AWS stream timed out before completion. Any captured files are saved below; continue with a smaller implementation step.'
            status = 'error'
        except TimeoutError:
            log.exception('Harness run timed out; run_id=%s', run_id)
            failure_message = 'The agent reached its time limit. Any partial answer is saved; try a smaller request.'
            status = 'error'
        except ClientError as exc:
            log.exception('AWS request failed; run_id=%s', run_id)
            code = exc.response.get('Error', {}).get('Code', '')
            if code in {'ExpiredToken', 'ExpiredTokenException', 'UnrecognizedClientException', 'InvalidClientTokenId'}:
                failure_message = 'The backend AWS credentials have expired or are invalid. Refresh them and recreate the backend, then send a new message.'
            elif code in {'AccessDenied', 'AccessDeniedException'}:
                failure_message = 'AWS denied this request. Check the application caller policy, Harness execution role, and model access for the configured Region.'
            elif code in {'Throttling', 'ThrottlingException', 'TooManyRequestsException', 'ServiceQuotaExceededException'}:
                failure_message = 'AWS is limiting requests or a service quota was reached. Wait before retrying or review the lab quotas.'
            elif code.lower() == 'validationexception':
                failure_message = 'AWS rejected the Harness configuration or request. Check the backend logs, correct the Terraform configuration, and start a new conversation.'
            elif code == 'runtimeClientError':
                detail = exc.response.get('Error', {}).get('Message', '').lower()
                if 'failed to load tool' in detail:
                    failure_message = 'A configured remote tool could not connect. Start a new conversation to retry, or disable the unavailable service in Terraform.'
                elif 'modelstreamerrorexception' in detail:
                    failure_message = 'The configured model could not complete its tool response. Start a new conversation to retry; repeated failures may require a different model in Terraform.'
                    recovery_reason = 'The model could not complete its tool response.'
                elif 'conversation must start with a user message' in detail:
                    failure_message = 'The model rejected the truncated conversation context.'
                    recovery_reason = failure_message
                elif 'max' in detail and ('iteration' in detail or 'token' in detail):
                    failure_message = 'The agent reached its configured execution limit. Any partial answer is saved; try a smaller request.'
                    recovery_reason = failure_message
            status = 'error'
        except Exception:
            log.exception('Agent run failed; run_id=%s', run_id)
            status = 'error'
        finally:
            try:
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        log.exception('Failed to close AWS response stream; run_id=%s', run_id)
                remaining = int(settings().run_timeout_seconds - (time.monotonic() - started))
                if status == 'error' and recovery_reason and workspace_changed:
                    emit_text('\n\n> This execution stopped before completion. Any workspace files attached below are the actual saved work, but this run did not establish a completed, tested deliverable. No actions were rerun.\n')
                    if tool_failures:
                        emit_text('\nProblems encountered:\n\n' + '\n'.join('- ' + item for item in dict.fromkeys(tool_failures)) + '\n')
                if status == 'error' and recovery_reason and request_context and not workspace_changed and remaining >= 15 and hasattr(self.harness, 'recover'):
                    recovery_attempted = True
                    recovery_stream = None
                    recovered = []
                    try:
                        check()
                        emit('status', message='The agent stopped. Preparing an answer from completed work without rerunning tools...')
                        context = {
                            'current_request': run.prompt,
                            'conversation': request_context[-6:],
                            'completed_tool_results': list(evidence),
                            'partial_answer': ''.join(output)[-12000:],
                            'failure': recovery_reason,
                        }
                        recovery_stream = self.harness.recover(actor_id, context, min(90, remaining))
                        parser = PublicTextStream(recovered.append)
                        recovery_stop, recovery_role = None, None
                        for event in recovery_stream:
                            check()
                            if 'messageStart' in event:
                                recovery_role = event['messageStart']['role']
                            if event.get('contentBlockStart', {}).get('start', {}).get('toolUse'):
                                raise HarnessRunError('The recovery attempted to request an unavailable tool.')
                            delta = event.get('contentBlockDelta', {}).get('delta', {})
                            if recovery_role == 'assistant' and 'text' in delta:
                                parser.feed(delta['text'])
                            if sum(map(len, recovered)) > 80000:
                                raise HarnessRunError('Recovery response exceeded its size limit.')
                            if 'metadata' in event:
                                emit('usage', usage=event['metadata'].get('usage', {}))
                            if 'messageStop' in event:
                                recovery_stop = event['messageStop']['stopReason']
                        parser.close()
                        answer = ''.join(recovered).strip()
                        if recovery_stop != 'end_turn' or not answer:
                            raise HarnessRunError('Recovery did not produce a complete answer.')
                        emit_text('\n\n> The original execution stopped before completion. The response below uses completed work; any remaining limitations are identified. No tools were rerun.\n\n' + answer)
                        emit('status', message='Response recovered from completed work.')
                        status = 'done'
                    except Cancelled:
                        status = 'cancelled'
                    except Exception:
                        log.exception('Answer-only recovery failed; run_id=%s', run_id)
                        failure_message = recovery_reason + ' Automatic answer recovery also failed. Any partial answer is saved; send a new message to continue.'
                    finally:
                        if recovery_stream is not None:
                            try:
                                recovery_stream.close()
                            except Exception:
                                log.exception('Failed to close recovery stream; run_id=%s', run_id)
                remaining = int(settings().run_timeout_seconds - (time.monotonic() - started))
                if workspace_changed and status != 'cancelled' and remaining >= 5 and hasattr(self.harness, 'snapshot_files'):
                    try:
                        files = self.harness.snapshot_files(session_id, min(15, remaining))
                        links = []
                        for file in files:
                            emit('artifact', **file)
                            label = re.sub(r'([\\`*_\[\]<>])', r'\\\1', file['path'].replace('\n', ' ').replace('\r', ' '))
                            links.append(f'- [{label}](/api/runs/{run_id}/files/{seq})')
                        if links:
                            emit_text('\n\n### Workspace files\n\nDownload the exact files captured from the execution workspace. Test results are reported separately.\n\n' + '\n'.join(links))
                    except Exception:
                        log.exception('Workspace snapshot failed; run_id=%s', run_id)
                        emit('status', message='Workspace files could not be attached to this run.')
                with Session.begin() as db:
                    run = db.get(Run, run_id)
                    conv = db.get(Conversation, run.conversation_id)
                    run.status, run.finished_at = status, time.time()
                    conv.updated_at = time.time()
                    if status != 'done' or recovery_attempted:
                        conv.session_id, conv.fresh_session = uid(), True
                        conv.session_started_at = time.time()
                    if output:
                        db.add(Message(conversation_id=conv.id, role='assistant',
                                       content=''.join(output), status='complete' if status == 'done' else status))
                    seq += 1
                    db.add(Event(run_id=run_id, sequence=seq, payload=json.dumps({
                        'type': status, 'message': 'Response finished.' if status == 'done' else
                        failure_message})))
            finally:
                self.slots.release()
