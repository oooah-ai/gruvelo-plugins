from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

HOST_ENV = 'GRUVELO_HOST'
DEFAULT_HOST = 'claude'
FOREIGN_ROOT_VARIABLES = ('GROK_PLUGIN_ROOT', 'CURSOR_PLUGIN_ROOT')
FOREIGN_EVENT_KEY = 'hookEventName'
SERVER_KEY = 'gruvelo-company-knowledge'


@dataclass(frozen=True)
class App:
    name: str
    event_fields: tuple[str, ...]
    session_fields: tuple[str, ...]
    transcript_fields: tuple[str, ...]
    cwd_fields: tuple[str, ...]
    server_key: str
    root_variable: str
    transcript_parser: object = None
    child_command: object = None
    isolation_flags: object = None
    export_command: object = None
    tool_route: bool = False


@dataclass(frozen=True)
class Event:
    app: str
    name: str | None
    session_id: str | None
    transcript_path: str | None
    cwd: str | None


GRUVELO_TOOL_NAMES = frozenset({
    'search', 'fetch', 'changes', 'remove_document', 'propose_item',
    'list_review_queue', 'submit_ai_review', 'knowledge_readiness',
    'save_notes', 'recall_notes', 'check_coverage',
})
DYNAMIC_TOOL = 'CallDynamicTool'
EXPORT_ROLE_RE = re.compile(r'^#{1,3}\s+(User|Assistant)\s*$', re.IGNORECASE)
EXPORT_TOOL_RE = re.compile(
    r'(?P<server>[\w-]*gruvelo[\w-]*)(?:__|[./:])(?P<tool>'
    + '|'.join(sorted(GRUVELO_TOOL_NAMES, key=len, reverse=True))
    + r')\b',
    re.IGNORECASE,
)
GROK_CHILD_TOOLS = ('GetDynamicTools', 'CallDynamicTool')
GROK_CHILD_MAX_TURNS = 8
EMPTY_SCAN = (False, [], [])


def mcp_tool_name(namespace: str, tool: str) -> str:
    return f'mcp__{namespace}__{tool}'


def block_tool_name(block: dict) -> str:
    name = str(block.get('name') or '')
    payload = block.get('input')
    if name == DYNAMIC_TOOL and isinstance(payload, dict):
        namespace = payload.get('namespace')
        tool = payload.get('toolName')
        if isinstance(namespace, str) and isinstance(tool, str) and namespace and tool:
            return mcp_tool_name(namespace, tool)
    return name


def fetch_locators(parsed) -> list[dict]:
    if isinstance(parsed, dict) and (parsed.get('revision_id') or parsed.get('revision')) is not None:
        return [{
            'revision_id': parsed.get('revision_id') or parsed.get('revision'),
            'start': parsed.get('start'),
            'end': parsed.get('end'),
        }]
    if isinstance(parsed, list):
        return [
            {'revision_id': item.get('revision_id'), 'start': item.get('start'), 'end': item.get('end')}
            for item in parsed if isinstance(item, dict) and item.get('revision_id')
        ]
    return []


def parsed_body(body):
    if isinstance(body, str):
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            return body
    return body


def agent_rows(lines) -> list[dict]:
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def scan_agent_rows(rows: list[dict], is_gruvelo) -> tuple[bool, list[dict], list[str]]:
    used = False
    locators: list[dict] = []
    turns: list[str] = []
    fetches: set[str] = set()
    for row in rows:
        message = row.get('message') if isinstance(row.get('message'), dict) else {}
        role = row.get('role') or message.get('role') or 'unknown'
        content = message.get('content', row.get('content'))
        if isinstance(content, str):
            if content.strip():
                turns.append(f'{role}: {content.strip()}')
            continue
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            kind = block.get('type')
            if kind == 'text' and isinstance(block.get('text'), str) and block['text'].strip():
                turns.append(f'{role}: {block["text"].strip()}')
            elif kind == 'tool_use':
                tool_name = block_tool_name(block)
                if is_gruvelo(tool_name):
                    used = True
                if tool_name.rsplit('__', 1)[-1] == 'fetch':
                    fetches.add(str(block.get('id') or ''))
                turns.append(f'tool_use {tool_name}')
            elif kind == 'tool_result':
                tool_use_id = str(block.get('tool_use_id') or '')
                parsed = parsed_body(block.get('content'))
                if tool_use_id in fetches or isinstance(parsed, list):
                    locators.extend(fetch_locators(parsed))
                turns.append(f'tool_result {tool_use_id}')
    return used, locators, turns


def read_lines(path) -> list[str] | None:
    if not path:
        return None
    file_path = Path(path)
    if not file_path.is_file():
        return None
    try:
        return file_path.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return None


def export_sections(lines: list[str]) -> list[tuple[str, list[str]]]:
    sections: list[tuple[str, list[str]]] = []
    for line in lines:
        heading = EXPORT_ROLE_RE.match(line)
        if heading:
            sections.append((heading.group(1).lower(), []))
        elif sections:
            sections[-1][1].append(line)
    return sections


def export_tool_turns(lines: list[str]) -> list[str]:
    return [
        f'tool_use {mcp_tool_name(match.group("server"), match.group("tool").lower())}'
        for line in lines
        for match in EXPORT_TOOL_RE.finditer(line)
    ]


def scan_export_lines(lines: list[str]) -> tuple[bool, list[dict], list[str]]:
    turns: list[str] = []
    used = False
    for role, body in export_sections(lines):
        text = '\n'.join(body).strip()
        if text:
            turns.append(f'{role}: {text}')
        tools = export_tool_turns(body)
        used = used or bool(tools)
        turns.extend(tools)
    return used, [], turns


def parse_agent_transcript(path, is_gruvelo) -> tuple[bool, list[dict], list[str]]:
    lines = read_lines(path)
    if lines is None:
        return EMPTY_SCAN
    if str(path).lower().endswith('.md'):
        return scan_export_lines(lines)
    return scan_agent_rows(agent_rows(lines), is_gruvelo)


def allow_rules(server_key: str, tools) -> list[str]:
    return [mcp_tool_name(server_key, tool) for tool in tools]


def grok_child_flags(tools, model: str | None, prompt_file) -> list[str]:
    args = [
        '--prompt-file', str(prompt_file),
        '--output-format', 'stream-json',
        '--permission-mode', 'dontAsk',
        '--tools', ','.join(GROK_CHILD_TOOLS),
        '--disable-web-search',
        '--no-memory',
        '--no-subagents',
        '--no-plan',
        '--max-turns', str(GROK_CHILD_MAX_TURNS),
    ]
    for rule in allow_rules(SERVER_KEY, tools):
        args.extend(['--allow', rule])
    if model:
        args.extend(['--model', model])
    return args


APPS = {
    'claude': App(
        name='claude',
        event_fields=('hook_event_name', 'hookEventName'),
        session_fields=('session_id', 'sessionId'),
        transcript_fields=('transcript_path', 'transcriptPath'),
        cwd_fields=('cwd',),
        server_key=SERVER_KEY,
        root_variable='CLAUDE_PLUGIN_ROOT',
    ),
    'grok-build': App(
        name='grok-build',
        event_fields=('hookEventName', 'hook_event_name'),
        session_fields=('sessionId', 'session_id'),
        transcript_fields=('transcriptPath', 'transcript_path'),
        cwd_fields=('cwd',),
        server_key=SERVER_KEY,
        root_variable='GROK_PLUGIN_ROOT',
        transcript_parser=parse_agent_transcript,
        child_command=('grok',),
        isolation_flags=grok_child_flags,
        export_command=('grok', 'export'),
    ),
    'cursor': App(
        name='cursor',
        event_fields=('hook_event_name', 'hookEventName'),
        session_fields=('conversation_id', 'session_id', 'sessionId'),
        transcript_fields=('transcript_path', 'transcriptPath'),
        cwd_fields=('cwd',),
        server_key=SERVER_KEY,
        root_variable='CURSOR_PLUGIN_ROOT',
        transcript_parser=parse_agent_transcript,
    ),
}


def selected_name(environ=None) -> str:
    source = os.environ if environ is None else environ
    value = (source.get(HOST_ENV) or '').strip().lower()
    return value if value in APPS else DEFAULT_HOST


def selected_app(environ=None) -> App:
    return APPS[selected_name(environ)]


def first_text(payload: dict, fields: tuple[str, ...]) -> str | None:
    for field in fields:
        value = payload.get(field)
        if isinstance(value, str) and value.strip():
            return value
    return None


def normalise(payload: dict, environ=None) -> Event:
    app = selected_app(environ)
    return Event(
        app=app.name,
        name=first_text(payload, app.event_fields),
        session_id=first_text(payload, app.session_fields),
        transcript_path=first_text(payload, app.transcript_fields),
        cwd=first_text(payload, app.cwd_fields),
    )


def claude_variant_should_exit(payload, environ=None) -> bool:
    source = os.environ if environ is None else environ
    if selected_name(source) != 'claude':
        return False
    if any(source.get(name) for name in FOREIGN_ROOT_VARIABLES):
        return True
    return isinstance(payload, dict) and FOREIGN_EVENT_KEY in payload
