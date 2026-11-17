#!/usr/bin/env python3
"""Generate random local credentials. Never overwrites an existing .env."""
import os
import secrets
from pathlib import Path
root = Path(__file__).resolve().parent.parent
path = root / '.env'
if path.exists():
    raise SystemExit('.env already exists; edit it explicitly. No changes made.')
text = (root / '.env.example').read_text()
for key, length in [('POSTGRES_PASSWORD',24), ('APP_SECRET',32), ('SEED_PASSWORD',16)]:
    text = text.replace(f'{key}=GENERATED_BY_SCRIPT', f'{key}={secrets.token_hex(length)}')
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, 'w') as output:
    output.write(text)
print('Created .env. Read SEED_EMAIL and SEED_PASSWORD there to sign in.')
