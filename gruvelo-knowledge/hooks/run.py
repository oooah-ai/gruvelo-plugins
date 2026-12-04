#!/usr/bin/env python3
"""Detached capture worker: local pre-check, then summarise via headless claude -p."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import server_block  # noqa: E402

STATE_DIR = Path.home() / '.config' / 'gruvelo'
STATE_PATH = STATE_DIR / 'capture.json'
LOG_PATH = STATE_DIR / 'capture.log'
MCP_URL = server_block.MCP_URL
SERVER_KEY = server_block.SERVER_KEY
GRUVELO_TOOLS = frozenset({
    'search', 'fetch', 'changes', 'remove_document', 'propose_item',
    'list_review_queue', 'submit_ai_review', 'knowledge_readiness',
    'save_notes', 'recall_notes', 'check_coverage',
})
GRUVELO_ONLY_TOOLS = GRUVELO_TOOLS - {'search', 'fetch', 'changes'}
CONNECTOR_TOOL_RE = re.compile(
    r'^mcp__[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}__(?P<tool>[a-z0-9_]+)$'
)
STOP_DEBOUNCE_S = 30 * 60
EXCERPT_CHARS = 40_000
CHILD_TIMEOUT_S = 120
TOOL_TURN_PREFIXES = ('tool_use ', 'tool_result ')
SESSIONS_KEPT = 200


def trimmed(per_session: dict) -> dict:
    return dict(list(per_session.items())[-SESSIONS_KEPT:])


def log(message: str) -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open('a', encoding='utf-8') as handle:
            handle.write(message.rstrip() + '\n')
    except OSError:
        pass


def load_state() -> dict | None:
    try:
        raw = json.loads(STATE_PATH.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError, TypeError):
        return None
    if not isinstance(raw, dict):
        return None
    mode = raw.get('mode')
    if mode not in ('gruvelo', 'all'):
        return None
    raw.pop('pending', None)
    return raw


def save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    tmp.replace(STATE_PATH)


def mcp_config_paths() -> list[Path]:
    home = Path.home()
    return [
        home / '.claude.json',
        home / '.claude' / 'settings.json',
        Path.cwd() / '.mcp.json',
        Path.cwd() / '.claude' / 'settings.json',
    ]


def configured_gruvelo_servers() -> set[str]:
    names = {SERVER_KEY}
    for path in mcp_config_paths():
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError, TypeError):
            continue
        servers = data.get('mcpServers') if isinstance(data, dict) else None
        if not isinstance(servers, dict):
            continue
        for name, conf in servers.items():
            if not isinstance(conf, dict):
                continue
            url = str(conf.get('url') or '')
            if 'gruvelo' in url.lower() or url.rstrip('/') == MCP_URL.rstrip('/'):
                names.add(str(name))
    return names


def tool_is_gruvelo(tool_name: str, servers: set[str]) -> bool:
    name = tool_name or ''
    lower = name.lower()
    if 'gruvelo' in lower and any(t in lower for t in GRUVELO_TOOLS):
        return True
    for server in servers:
        prefix = f'mcp__{server}__'
        plugin_prefix = f'mcp__plugin_'
        if name.startswith(prefix) or (
            name.startswith(plugin_prefix) and f'_{server}__' in name
        ):
            tool = name.rsplit('__', 1)[-1]
            if tool in GRUVELO_TOOLS:
                return True
    if 'connector' in lower and 'gruvelo' in lower:
        return True
    connector = CONNECTOR_TOOL_RE.match(name)
    return bool(connector and connector.group('tool') in GRUVELO_ONLY_TOOLS)


def scan_transcript(path: str | None) -> tuple[bool, list[dict], list[str]]:
    if not path:
        return False, [], []
    file_path = Path(path)
    if not file_path.is_file():
        return False, [], []
    servers = configured_gruvelo_servers()
    used = False
    locators: list[dict] = []
    turns: list[str] = []
    try:
        lines = file_path.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return False, [], []
    pending_fetch: dict[str, dict] = {}
    for line in lines:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict):
            continue
        msg = row.get('message') if isinstance(row.get('message'), dict) else row
        role = msg.get('role') or row.get('type')
        content = msg.get('content')
        if isinstance(content, str) and content.strip():
            turns.append(f'{role or "unknown"}: {content.strip()}')
        elif isinstance(content, list):
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = block.get('type')
                if btype == 'text' and isinstance(block.get('text'), str) and block['text'].strip():
                    turns.append(f'{role or "unknown"}: {block["text"].strip()}')
                elif btype == 'tool_use':
                    tool_name = str(block.get('name') or '')
                    if tool_is_gruvelo(tool_name, servers):
                        used = True
                    if tool_name.endswith('fetch') or tool_name.rsplit('__', 1)[-1] == 'fetch':
                        pending_fetch[str(block.get('id') or '')] = block.get('input') or {}
                    turns.append(f'tool_use {tool_name}')
                elif btype == 'tool_result':
                    tool_use_id = str(block.get('tool_use_id') or '')
                    body = block.get('content')
                    parsed = body
                    if isinstance(body, str):
                        try:
                            parsed = json.loads(body)
                        except json.JSONDecodeError:
                            parsed = body
                    if isinstance(parsed, dict) and tool_use_id in pending_fetch:
                        revision = parsed.get('revision_id') or parsed.get('revision')
                        start = parsed.get('start')
                        end = parsed.get('end')
                        if revision is not None:
                            locators.append({
                                'revision_id': revision,
                                'start': start,
                                'end': end,
                            })
                    if isinstance(parsed, list):
                        for item in parsed:
                            if isinstance(item, dict) and item.get('revision_id'):
                                locators.append({
                                    'revision_id': item.get('revision_id'),
                                    'start': item.get('start'),
                                    'end': item.get('end'),
                                })
                    turns.append(f'tool_result {tool_use_id}')
        elif content is None and isinstance(row.get('content'), str) and row['content'].strip():
            turns.append(f'{role or "unknown"}: {row["content"].strip()}')
    return used, locators, turns


def excluded(cwd: str | None, prefixes: list) -> bool:
    if not cwd or not prefixes:
        return False
    path = os.path.abspath(cwd)
    for prefix in prefixes:
        if not isinstance(prefix, str) or not prefix:
            continue
        root = os.path.abspath(os.path.expanduser(prefix))
        if path == root or path.startswith(root + os.sep):
            return True
    return False


def _allowed_from_payload(payload) -> bool | None:
    """Pull capture.allowed from a knowledge_readiness tool payload only."""
    if not isinstance(payload, dict):
        return None
    capture = payload.get('capture')
    if isinstance(capture, dict) and isinstance(capture.get('allowed'), bool):
        return capture['allowed']
    for key in ('knowledge_readiness', 'structuredContent', 'structured_content'):
        nested = payload.get(key)
        if isinstance(nested, dict):
            found = _allowed_from_payload(nested)
            if found is not None:
                return found
    return None


def _payloads_from_tool_result_content(content):
    """Yield JSON objects carried inside a tool_result content value."""
    if isinstance(content, dict):
        yield content
        return
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            return
        if isinstance(parsed, dict):
            yield parsed
        elif isinstance(parsed, list):
            for item in parsed:
                if isinstance(item, dict):
                    yield item
        return
    if isinstance(content, list):
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get('type') == 'text' and isinstance(block.get('text'), str):
                yield from _payloads_from_tool_result_content(block['text'])
            else:
                yield from _payloads_from_tool_result_content(block)


# Model-authored under --json-schema / final reply. Never walk these for tool_result.
_MODEL_AUTHORED_KEYS = frozenset({
    'structured_output', 'structuredOutput', 'result', 'capture',
})


def _walk_tool_results(node, found: list):
    """Collect host tool_result blocks. Do not descend into model-authored keys."""
    if isinstance(node, dict):
        if node.get('type') == 'tool_result':
            found.append(node)
        results = node.get('tool_results')
        if isinstance(results, list):
            for item in results:
                if isinstance(item, dict) and (
                    item.get('type') == 'tool_result'
                    or 'tool_use_id' in item
                    or 'toolUseId' in item
                ):
                    found.append(item)
        for key, value in node.items():
            if key in _MODEL_AUTHORED_KEYS:
                continue
            if key == 'tool_results':
                continue
            _walk_tool_results(value, found)
    elif isinstance(node, list):
        for item in node:
            _walk_tool_results(item, found)


def parse_capture_allowed(output: str) -> bool | None:
    """Read capture.allowed only from host tool_result payloads.

    Never authorise from model reply text, or from forged tool_result blocks
    nested under structured_output / result / top-level capture.
    """
    nodes = []
    try:
        nodes.append(json.loads(output))
    except json.JSONDecodeError:
        for line in output.splitlines():
            line = line.strip()
            if not line.startswith('{'):
                continue
            try:
                nodes.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    tool_results = []
    for node in nodes:
        _walk_tool_results(node, tool_results)
    for block in tool_results:
        for payload in _payloads_from_tool_result_content(block.get('content')):
            allowed = _allowed_from_payload(payload)
            if allowed is not None:
                return allowed
        allowed = _allowed_from_payload(block)
        if allowed is not None and (
            block.get('type') == 'tool_result'
            or 'tool_use_id' in block
            or 'toolUseId' in block
        ):
            return allowed
    return None


def claude_bin() -> str | None:
    return shutil.which('claude')


def run_claude(args: list[str], prompt: str, env: dict) -> tuple[int, str]:
    binary = claude_bin()
    if not binary:
        log('run: claude binary missing')
        return 127, ''
    try:
        completed = subprocess.run(  # noqa: S603
            [binary, '-p', *args],
            input=prompt,
            text=True,
            capture_output=True,
            timeout=CHILD_TIMEOUT_S,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        log('run: claude timeout')
        return 124, ''
    except OSError as exc:
        log(f'run: claude failed: {exc}')
        return 1, ''
    return completed.returncode, (completed.stdout or '') + (completed.stderr or '')


SUMMARISE_ALLOWED_TOOLS = ','.join((
    'mcp__gruvelo-company-knowledge__recall_notes',
    'mcp__gruvelo-company-knowledge__save_notes',
))


def isolation_args(plugin_root: Path, mcp_path: Path, settings_path: Path, allowed: str, model: str | None) -> list[str]:
    args = [
        '--output-format', 'stream-json',
        '--verbose',
        '--json-schema', json.dumps({
            'type': 'object',
            'additionalProperties': True,
        }),
        '--strict-mcp-config',
        '--mcp-config', str(mcp_path),
        '--settings', str(settings_path),
        '--setting-sources', '',
        '--no-session-persistence',
        '--tools', '',
        '--permission-mode', 'dontAsk',
        '--allowedTools', allowed,
    ]
    if model:
        args.extend(['--model', model])
    return args


def write_atomically(path: Path, text: str) -> Path:
    scratch = path.with_name(f'{path.name}.{os.getpid()}.tmp')
    scratch.write_text(text, encoding='utf-8')
    scratch.replace(path)
    return path


def write_temp_mcp(plugin_root: Path) -> Path:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    return write_atomically(STATE_DIR / 'capture-mcp.json', server_block.mcp_document_text())


def server_status(output: str) -> str | None:
    for line in output.splitlines():
        line = line.strip()
        if not line.startswith('{'):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict) or event.get('type') != 'system' or event.get('subtype') != 'init':
            continue
        for server in event.get('mcp_servers') or []:
            if isinstance(server, dict) and server.get('name') == SERVER_KEY:
                status = server.get('status')
                return status if isinstance(status, str) else None
    return None


def needs_sign_in(output: str) -> bool:
    status = server_status(output)
    return status is not None and status != 'connected'


def registered_in_user_config() -> bool:
    try:
        data = json.loads((Path.home() / '.claude.json').read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError, TypeError):
        return False
    servers = data.get('mcpServers') if isinstance(data, dict) else None
    return isinstance(servers, dict) and SERVER_KEY in servers


def log_sign_in_needed(stage: str) -> None:
    log(f'run: {stage} authentication failed, the Gruvelo server needs a sign-in. Run:')
    add_command, login_command = server_block.sign_in_commands()
    if registered_in_user_config():
        log(f'  {login_command}')
        return
    log(f'  {add_command}')
    log(f'  {login_command}')
    log(f'  If port {server_block.CALLBACK_PORTS[0]} is busy, re-add with --callback-port one of '
        f'{", ".join(str(p) for p in server_block.CALLBACK_PORTS[1:])}')


def write_child_settings(plugin_root: Path) -> Path:
    source = HERE / 'child-settings.json'
    text = source.read_text(encoding='utf-8').replace(
        '${CLAUDE_PLUGIN_ROOT}',
        str(plugin_root),
    )
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    return write_atomically(STATE_DIR / 'capture-child-settings.json', text)


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except Exception:
        log('run: invalid stdin')
        return 0
    if not isinstance(event, dict):
        return 0

    state = load_state()
    if state is None:
        return 0

    cwd = event.get('cwd')
    if excluded(str(cwd) if cwd else None, list(state.get('excluded_prefixes') or [])):
        return 0

    session_id = str(event.get('session_id') or '')
    hook_event = str(event.get('hook_event_name') or '')
    now = time.time()
    last = state.get('last_capture') if isinstance(state.get('last_capture'), dict) else {}
    if hook_event == 'Stop' and session_id:
        previous = last.get(session_id)
        if isinstance(previous, (int, float)) and now - float(previous) < STOP_DEBOUNCE_S:
            return 0

    used, locators, turns = scan_transcript(event.get('transcript_path'))
    mode = state['mode']
    if mode == 'gruvelo' and not used:
        return 0

    captured = state.get('captured_turns') if isinstance(state.get('captured_turns'), dict) else {}
    already = captured.get(session_id) if isinstance(captured.get(session_id), int) else 0
    new_turns = turns[already:]
    if not any(not turn.startswith(TOOL_TURN_PREFIXES) for turn in new_turns):
        return 0
    excerpt = '\n'.join(new_turns)[-EXCERPT_CHARS:]

    plugin_root = Path(os.environ.get('CLAUDE_PLUGIN_ROOT') or HERE.parent)
    mcp_path = write_temp_mcp(plugin_root)
    settings_path = write_child_settings(plugin_root)
    env = os.environ.copy()
    env['GRUVELO_CAPTURE_CHILD'] = '1'
    env['CLAUDE_PLUGIN_ROOT'] = str(plugin_root)
    model = state.get('model') if isinstance(state.get('model'), str) else None

    pre_prompt = (
        'Call knowledge_readiness once. Do not summarise. '
        'Do not invent capture.allowed; use only the tool result.'
    )
    code, out = run_claude(
        isolation_args(plugin_root, mcp_path, settings_path, 'mcp__gruvelo-company-knowledge__knowledge_readiness', model),
        pre_prompt,
        env,
    )
    if needs_sign_in(out):
        log_sign_in_needed('pre-check')
        return 0
    if code == 401:
        log('run: pre-check 401')
        return 0
    allowed = parse_capture_allowed(out)
    if allowed is not True:
        log('run: pre-check refused or unreadable')
        return 0

    request_id = str(uuid.uuid4())
    prompt_path = HERE / 'summarise-prompt.md'
    try:
        summarise_rules = prompt_path.read_text(encoding='utf-8')
    except OSError:
        summarise_rules = 'Call save_notes with up to 5 decision notes.'
    summarise_prompt = (
        f'{summarise_rules}\n\n'
        f'mode={mode}\n'
        f'client_session_id={session_id}\n'
        f'request_id={request_id}\n'
        f'claimed_model={model or "default"}\n'
        f'locators={json.dumps(locators[:20])}\n\n'
        f'Session excerpt:\n{excerpt}\n'
    )
    code, out = run_claude(
        isolation_args(plugin_root, mcp_path, settings_path, SUMMARISE_ALLOWED_TOOLS, model),
        summarise_prompt,
        env,
    )
    if needs_sign_in(out):
        log_sign_in_needed('summarise')
        return 0
    if code != 0:
        log(f'run: summarise exit {code}')
        return 0
    if session_id:
        last[session_id] = now
        captured[session_id] = len(turns)
        state['last_capture'] = trimmed(last)
        state['captured_turns'] = trimmed(captured)
        try:
            save_state(state)
        except OSError:
            pass
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        log(f'run: {exc}')
        raise SystemExit(0) from None
