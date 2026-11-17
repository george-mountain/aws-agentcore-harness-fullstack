import os
import subprocess
import sys
from pathlib import Path


def main() -> None:
    """Run bounded project tests with standard subprocess tracing propagators."""
    environment = os.environ.copy()
    environment['OTEL_PROPAGATORS'] = 'tracecontext,baggage'
    subprocess.run(
        [sys.executable, '-m', 'unittest', 'discover', '-s', str(Path(__file__).parent), '-v'],
        env=environment, timeout=30, check=True,
    )


if __name__ == '__main__':
    main()
