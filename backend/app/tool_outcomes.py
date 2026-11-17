import json


def tool_failure(status: str, content: str) -> str | None:
    """Recognize execution failures inside successful tool transports without exposing raw output."""
    try:
        payload = json.loads(content)
    except (ValueError, TypeError):
        payload = None
    if isinstance(payload, dict):
        for key in ('exit_code', 'exitCode', 'returncode'):
            code = payload.get(key)
            if isinstance(code, int) and code != 0:
                return f'Command exited with status {code}.'
        if payload.get('isError') is True:
            return 'The tool reported an execution error.'
    if status == 'error':
        if 'path' in content and 'not absolute' in content:
            return 'File tools require an absolute workspace path.'
        if 'FileNotFoundError' in content or 'No such file or directory' in content:
            return 'File not found in this tool’s workspace.'
        return 'The tool could not complete this operation.'
    return None
