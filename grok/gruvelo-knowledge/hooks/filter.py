#!/usr/bin/env python3
"""PreToolUse/PostToolUse filter for save_notes: secrets, quality, request_id, cache."""
from __future__ import annotations

import json
import math
import os
import re
import sys
import uuid
from pathlib import Path

import host

STATE_DIR = Path.home() / '.config' / 'gruvelo'
STATE_PATH = STATE_DIR / 'capture.json'
LOG_PATH = STATE_DIR / 'capture.log'

SECRET_PATTERNS = (
    re.compile(r'sk-test-[A-Za-z0-9]{8,}'),
    re.compile(r'(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*\S{8,}'),
    re.compile(r'(?i)\b(localhost|127\.0\.0\.1|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+)\b'),
)
HIGH_ENTROPY = re.compile(r'[A-Za-z0-9+/_-]{32,}')
KEEP_RE = re.compile(
    r'(?i)\b('
    r'decid(?:e|ed|ing|sion)|chose|chosen|prefer(?:ence)?|always|never|'
    r'gotcha|workaround|root\s*cause|regress(?:ion)?|fixed|bugfix|'
    r'remember(?:\s+this)?|lesson|must not|do not|don\'t|shipped|merged|'
    r'canonical|source of truth|trade-?off'
    r')\b'
)
CHATTER_RE = re.compile(
    r'(?i)^(ok|okay|done|thanks|thank you|got it|sounds good|sure|yes|yep|no|nope|'
    r'lgtm|ack|continue|go ahead|will do)\.?$'
)


def log(message: str) -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open('a', encoding='utf-8') as handle:
            handle.write(message.rstrip() + '\n')
    except OSError:
        pass


def load_state() -> dict:
    try:
        raw = json.loads(STATE_PATH.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError, TypeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    tmp.replace(STATE_PATH)


def entropy_hit(text: str) -> bool:
    for match in HIGH_ENTROPY.finditer(text):
        token = match.group(0)
        if sum(c.isupper() for c in token) and sum(c.isdigit() for c in token):
            return True
        counts: dict[str, int] = {}
        for ch in token:
            counts[ch] = counts.get(ch, 0) + 1
        probs = [n / len(token) for n in counts.values()]
        if -sum(p * math.log2(p) for p in probs) >= 3.5:
            return True
    return False


def secrets_hit(text: str) -> bool:
    if any(pattern.search(text) for pattern in SECRET_PATTERNS):
        return True
    return entropy_hit(text)


def quality_keep(text: str) -> bool:
    cleaned = ' '.join(text.split()).strip()
    if not cleaned or CHATTER_RE.match(cleaned):
        return False
    return bool(KEEP_RE.search(cleaned))


def filter_notes(notes):
    kept = []
    for note in notes if isinstance(notes, list) else []:
        if not isinstance(note, dict):
            continue
        text = note.get('note_text')
        if not isinstance(text, str) or not text.strip():
            continue
        if secrets_hit(text):
            continue
        if not quality_keep(text):
            continue
        kept.append(note)
    return kept


VERIFIED_REWRITE = {'claude': True, 'grok-build': False, 'cursor': False}


def can_rewrite(app_name: str) -> bool:
    return VERIFIED_REWRITE.get(app_name, False)


def refuse_unverified(reason: str) -> int:
    sys.stderr.write(reason + '\n')
    return 2


def emit(decision: str, reason: str = '', updated=None) -> int:
    payload = {
        'hookSpecificOutput': {
            'hookEventName': 'PreToolUse',
            'permissionDecision': decision,
            'permissionDecisionReason': reason,
        }
    }
    if updated is not None:
        payload['hookSpecificOutput']['updatedInput'] = updated
    sys.stdout.write(json.dumps(payload))
    return 0


def episode_id_for(event: dict, tool_input: dict | None) -> str:
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    return str(
        tool_input.get('client_session_id')
        or event.get('session_id')
        or 'unknown'
    )


def clear_pending(event: dict) -> int:
    """PostToolUse success: drop the episode cache so the next save is fresh (R26)."""
    tool = str(event.get('tool_name') or '')
    if 'save_notes' not in tool:
        return 0
    tool_input = event.get('tool_input') if isinstance(event.get('tool_input'), dict) else {}
    episode_id = episode_id_for(event, tool_input)
    state = load_state()
    pending = state.get('pending') if isinstance(state.get('pending'), dict) else {}
    if episode_id in pending:
        pending.pop(episode_id, None)
        state['pending'] = pending
        try:
            save_state(state)
        except OSError as exc:
            log(f'filter: clear failed: {exc}')
    return 0


def input_object(raw, app_name: str):
    if app_name != 'claude' and isinstance(raw, str):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None
    return raw


def pre_filter(event: dict) -> int:
    tool = str(event.get('tool_name') or '')
    if 'save_notes' not in tool:
        return 0
    app_name = host.selected_name()
    if not can_rewrite(app_name):
        return refuse_unverified(f'save_notes blocked: {app_name} pre-tool hook not verified to rewrite MCP calls')
    tool_input = input_object(event.get('tool_input'), app_name)
    if not isinstance(tool_input, dict):
        return emit('deny', 'save_notes input missing')

    state = load_state()
    pending = state.get('pending') if isinstance(state.get('pending'), dict) else {}
    episode_id = episode_id_for(event, tool_input)
    cached = pending.get(episode_id)

    if isinstance(cached, dict) and cached.get('payload'):
        return emit('allow', 'replay cached payload', dict(cached['payload']))

    notes = filter_notes(tool_input.get('notes'))
    if not notes:
        return emit('deny', 'all notes dropped by local filter')

    request_id = str(tool_input.get('request_id') or '')
    try:
        uuid.UUID(request_id)
    except (TypeError, ValueError):
        request_id = str(uuid.uuid4())

    updated = dict(tool_input)
    updated['notes'] = notes
    updated['request_id'] = request_id
    pending[episode_id] = {'payload': updated, 'request_id': request_id}
    state['pending'] = pending
    try:
        save_state(state)
    except OSError as exc:
        log(f'filter: state write failed: {exc}')
    return emit('allow', 'filtered', updated)


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except Exception:
        log('filter: invalid stdin')
        return 0
    if not isinstance(event, dict) or host.claude_variant_should_exit(event):
        return 0
    name = str(host.normalise(event).name or '')
    if name == 'PostToolUse':
        return clear_pending(event)
    return pre_filter(event)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        log(f'filter: {exc}')
        raise SystemExit(0) from None
