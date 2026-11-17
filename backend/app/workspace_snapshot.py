import base64
import hashlib
import json
import os
import stat
from pathlib import Path


def snapshot(root: Path) -> list[dict[str, str]]:
    """Read bounded text and ZIP artifacts without following symlinks."""
    files = []
    total = 0
    archive_total = 0
    visited = 0
    excluded = {'venv', 'node_modules', '__pycache__', 'site-packages'}
    extensions = {'.py', '.md', '.txt', '.csv', '.json', '.toml', '.yaml', '.yml', '.ts', '.tsx', '.js', '.jsx', '.html', '.css', '.sh', '.sql', '.ini', '.cfg', '.lock'}
    for directory, directories, names, directory_fd in os.fwalk(root, follow_symlinks=False):
        relative = Path(directory).relative_to(root)
        directories[:] = sorted(name for name in directories if not name.startswith('.') and name not in excluded) if len(relative.parts) < 4 else []
        for name in sorted(names):
            visited += 1
            if visited > 200 or len(files) >= 20:
                return files
            archive = Path(name).suffix.lower() == '.zip'
            limit = 1048576 if archive else 65536
            if name.startswith('.') or (not archive and Path(name).suffix not in extensions and name not in {'Dockerfile', 'Makefile'}):
                continue
            try:
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
                with os.fdopen(fd, 'rb') as file:
                    info = os.fstat(file.fileno())
                    if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
                        continue
                    data = file.read(limit + 1)
                if len(data) > limit:
                    continue
                if archive:
                    if archive_total + len(data) > 2097152:
                        continue
                    files.append({'path': (relative / name).as_posix(), 'content': base64.b64encode(data).decode('ascii'),
                                  'encoding': 'base64', 'media_type': 'application/zip', 'sha256': hashlib.sha256(data).hexdigest()})
                    archive_total += len(data)
                    continue
                if total + len(data) > 262144 or b'\x00' in data:
                    continue
                content = data.decode('utf-8')
            except (OSError, UnicodeError):
                continue
            files.append({'path': (relative / name).as_posix(), 'content': content, 'sha256': hashlib.sha256(data).hexdigest()})
            total += len(data)
    return files


if __name__ == '__main__':
    print(json.dumps(snapshot(Path('/mnt/session'))))
