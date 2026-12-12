#!/usr/bin/env python3
"""SessionEnd / PreCompact / Stop entry: detach capture, return within one second."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import host  # noqa: E402
STATE_DIR = Path.home() / '.config' / 'gruvelo'
LOG_PATH = STATE_DIR / 'capture.log'


def log(message: str) -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open('a', encoding='utf-8') as handle:
            handle.write(' '.join(message.split()) + '\n')
    except OSError:
        pass


def main() -> int:
    if os.environ.get('GRUVELO_CAPTURE_CHILD') == '1':
        return 0
    try:
        raw = sys.stdin.read()
        event = json.loads(raw) if raw.strip() else {}
    except Exception:
        log('capture: invalid stdin')
        return 0
    if not isinstance(event, dict) or host.claude_variant_should_exit(event):
        return 0

    run_py = HERE / 'run.py'
    if not run_py.is_file():
        log('capture: run.py missing')
        return 0

    env = os.environ.copy()
    env['GRUVELO_CAPTURE_CHILD'] = '1'
    env.setdefault(host.selected_app().root_variable, str(HERE.parent))
    try:
        proc = subprocess.Popen(  # noqa: S603
            [sys.executable, str(run_py)],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            start_new_session=True,
        )
        assert proc.stdin is not None
        proc.stdin.write(json.dumps(event).encode('utf-8'))
        proc.stdin.close()
    except Exception as exc:  # noqa: BLE001
        log(f'capture: detach failed: {exc}')
        return 0
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        log(f'capture: {exc}')
        raise SystemExit(0) from None
