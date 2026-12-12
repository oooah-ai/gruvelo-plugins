from __future__ import annotations

import json

SERVER_KEY = 'gruvelo-company-knowledge'
MCP_URL = 'https://gruvelo.com/mcp'
CALLBACK_PORTS = (53871, 53872, 53873)
CLIENT_ID = '4b89b7c1-79a3-4b6a-b964-1e1ee48ecfbb'
GROK_BUILD_CLIENT_ID = '4e3e20f2-fd42-4421-9262-a5ed6b352051'
CURSOR_CLIENT_ID = '334b886e-7ac7-4d8b-8284-e410464d9ec2'
CLIENT_IDS = {
    'claude': CLIENT_ID,
    'grok-build': GROK_BUILD_CLIENT_ID,
    'cursor': CURSOR_CLIENT_ID,
}


def server_block() -> dict:
    return {'type': 'http', 'url': MCP_URL}


def mcp_document() -> dict:
    return {'mcpServers': {SERVER_KEY: server_block()}}


def mcp_document_text() -> str:
    return json.dumps(mcp_document(), indent=2) + '\n'


def sign_in_commands(port: int = CALLBACK_PORTS[0]) -> list[str]:
    return [
        f'claude mcp add --scope user --transport http --client-id {CLIENT_ID} '
        f'--callback-port {port} {SERVER_KEY} {MCP_URL}',
        f'claude mcp login {SERVER_KEY}',
    ]


def sign_in_lines(app: str = 'claude', port: int = CALLBACK_PORTS[0]) -> list[str]:
    if app == 'claude':
        return sign_in_commands(port)
    if app == 'grok-build':
        return [
            f'grok mcp login {SERVER_KEY}',
        ]
    if app == 'cursor':
        return [
            'Open Cursor Settings, then Tools and MCP, choose the Gruvelo server and select Connect.',
        ]
    raise ValueError(f'unknown app: {app}')
