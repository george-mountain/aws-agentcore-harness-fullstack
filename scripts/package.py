import subprocess
from pathlib import Path
from zipfile import ZipFile


def main() -> None:
    """Package the committed source without including untracked local credentials or generated files."""
    root = Path(__file__).resolve().parent.parent
    output = root.parent / 'agentcore-harness-starter.zip'
    subprocess.run([
        'git', '-C', str(root), 'archive', '--format=zip',
        '--prefix=' + root.name + '/', '--output=' + str(output), 'HEAD',
    ], check=True)
    with ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise SystemExit('ZIP verification failed.')
    print(output)


if __name__ == '__main__':
    main()
