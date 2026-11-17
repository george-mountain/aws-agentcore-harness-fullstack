import json
import sys
from pathlib import Path
root = Path(__file__).resolve().parent.parent
if len(sys.argv) > 2:
    raise SystemExit('Usage: python3 scripts/configure_aws.py [terraform-outputs.json]')
outputs = json.loads(Path(sys.argv[1]).read_text() if len(sys.argv) == 2 else sys.stdin.read())
updates = {'AGENT_MODE':'aws','HARNESS_ARN':outputs['harness_arn']['value'], 'AWS_REGION':outputs['aws_region']['value']}
if 'lab_config' in outputs:
    lab = outputs['lab_config']['value']
    updates['HARNESS_LAB_CONFIG'] = json.dumps(lab, separators=(',', ':'))
    limits = lab['limits']
    updates['RUN_TIMEOUT_SECONDS'] = str(limits['timeout_seconds'])
    updates['SESSION_IDLE_SECONDS'] = str(max(30, limits['idle_session_seconds'] - 30))
    updates['SESSION_MAX_SECONDS'] = str(max(60, limits['session_max_seconds'] - 60))
path = root / '.env'
if not path.exists():
    raise SystemExit('Run python3 scripts/init_env.py first.')
lines = path.read_text().splitlines()
for key,value in updates.items():
    if '\n' in value or '\r' in value:
        raise SystemExit('Invalid output value')
    lines = [line for line in lines if not line.startswith(key+'=')]
    lines.append(key+'='+value)
path.write_text('\n'.join(lines)+'\n')
path.chmod(0o600)
print('Configured AWS mode and synchronized lab capabilities. Recreate backend with the existing credentials overlay.')
