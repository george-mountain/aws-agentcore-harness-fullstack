import argparse
import http.cookiejar
import json
import hashlib
import urllib.request
from uuid import uuid4
from .config import settings

CASES = {
    'implementation': ('implement a complete apis using fastapi, fastmcp for an mcp server. any mcp server can be implemented. the goal is to have an end to end functioning mcp server', 'shell'),
    'repository_report': ('analyse the following github repo: https://github.com/george-mountain/Classic-Food-Delivery-System---Django\nafter that, write a brief report on what it does. show its connected components in diagrams', 'deepwiki'),
    'orders': ('Check order TS-1001 using get_order_status. Give its item and status.', 'get_order_status'),
    'time': ('Use get_current_time to tell me the current date and time in Asia/Tokyo.', 'get_current_time'),
    'search': ('Use get_current_time for the date, then use WebSearch to find one AWS announcement from the last seven days. Give its publication date and source URL. If none is found, say so.', 'WebSearch'),
    'answer': ('Use WebAnswer to explain what Amazon Bedrock AgentCore Harness does. Include one source URL.', 'WebAnswer'),
    'aws_docs': ('Use AWS Knowledge MCP to find the documentation for AgentCore Harness and summarize it in two sentences with the source URL.', 'aws_knowledge'),
    'repository': ('Use DeepWiki to read the documentation structure for the public fastapi/fastapi repository. Summarize three topics.', 'deepwiki'),
    'code': ('Use the code interpreter to compute the mean of [12, 18, 21, 25, 44]. Return the computed number.', 'code'),
    'browser': ('Use the browser tool to visit https://example.com and report its page heading. Do not use search or web_fetch.', 'browser'),
    'skill': ('Load the research-lab skill and summarize its instructions in two sentences. Do not search the web.', 'skills'),
    'files': ('Use the shell to create /mnt/session/harness-lab-check.txt containing hello from Harness, then read it back. Do not call AWS APIs.', 'shell'),
    'subagents': ('Use one subagent to explain Python list comprehensions in one sentence. Return its explanation. No web research needed.', 'subagent'),
}


def main() -> None:
    """Run selected live learning experiments through the authenticated application API."""
    parser = argparse.ArgumentParser()
    parser.add_argument('cases', nargs='+', choices=CASES)
    parser.add_argument('--base-url', default='http://frontend/api')
    args = parser.parse_args()
    config = settings()
    client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def request(path: str, data: dict | None = None) -> dict:
        body = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(args.base_url + path, data=body, headers={'Origin': config.public_origin, 'Content-Type': 'application/json'})
        with client.open(req, timeout=config.run_timeout_seconds + 30) as response:
            return json.load(response)

    request('/auth/login', {'email': config.seed_email, 'password': config.seed_password})
    failed = []
    for case in args.cases:
        prompt, expected = CASES[case]
        conversation = request('/conversations', {})
        run = request(f"/conversations/{conversation['id']}/runs", {'message': prompt, 'request_id': str(uuid4())})
        with client.open(args.base_url + f"/runs/{run['run_id']}/events?after=0", timeout=config.run_timeout_seconds + 30) as response:
            events = [json.loads(line) for line in response if line.strip()]
        activity = [event for event in events if event['type'] == 'tool']
        completed = [event for event in activity if event.get('state') == 'finished']
        matched = any(expected.lower() in (event.get('name', '') + ' ' + str(event.get('server', ''))).lower() for event in completed)
        answer = ''.join(event['text'] for event in events if event['type'] == 'token')
        artifacts = [event for event in events if event['type'] == 'artifact']
        passed = events[-1]['type'] == 'done' and matched and 'original execution stopped' not in answer
        if case == 'orders':
            passed = passed and 'shipped' in answer.lower() and 'headphones' in answer.lower()
        if case == 'code':
            passed = passed and '24' in answer
        if case == 'implementation':
            passed = passed and all(text in answer for text in ['FastAPI', 'FastMCP', '```'])
            files = {event['path'].rsplit('/', 1)[-1]: event for event in artifacts}
            passed = passed and {'main.py', 'test_main.py', 'requirements.txt'} <= files.keys()
            for artifact in artifacts:
                with client.open(args.base_url + f"/runs/{run['run_id']}/files/{artifact['sequence']}") as response:
                    data = response.read()
                passed = passed and data == artifact['content'].encode() and hashlib.sha256(data).hexdigest() == artifact['sha256']
        if case == 'repository_report':
            passed = passed and 'Django' in answer and '```' in answer
        print(json.dumps({'case': case, 'passed': passed, 'run_id': run['run_id'], 'terminal': events[-1], 'tools': activity, 'files': [{'path': file['path'], 'sha256': file['sha256']} for file in artifacts], 'answer': answer}, ensure_ascii=False), flush=True)
        if not passed:
            failed.append(case)
    if failed:
        raise SystemExit('Unverified experiments: ' + ', '.join(failed))


if __name__ == '__main__':
    main()
