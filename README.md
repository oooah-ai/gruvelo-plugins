# Gruvelo plugins

This marketplace carries the Gruvelo knowledge plugin for Claude Code, Cursor and Grok Build. It adds the Gruvelo connector and a short note at the start of each session that tells the app when to use it. It edits none of your files.

## Install in Claude Code

1. In Claude Code, type `/plugin marketplace add oooah-ai/gruvelo-plugins` and press Enter.
2. Type `/plugin install gruvelo-knowledge@gruvelo` and press Enter, then choose Install for you.
3. Type `/mcp`, select the Gruvelo server and sign in from its menu.

## Install in Cursor

1. Add the marketplace `oooah-ai/gruvelo-plugins` in Cursor and install `gruvelo-knowledge` from it.
2. Restart Cursor, open Cursor Settings, then Tools and MCP, choose the Gruvelo server and select Connect.

The plugin lives in `cursor/gruvelo-knowledge`, listed by `.cursor-plugin/marketplace.json`.

## Install in Grok Build

1. Run `grok plugin marketplace add oooah-ai/gruvelo-plugins`.
2. Run `grok plugin install gruvelo-knowledge@gruvelo`, then `grok mcp login gruvelo-company-knowledge`.

The plugin lives in `grok/gruvelo-knowledge`, listed by `.grok-plugin/marketplace.json`.

## Releases

Every release is tagged `v<version>`, and `main` only ever moves to a tagged release. To stay on one release, add the marketplace with its tag, for example `/plugin marketplace add oooah-ai/gruvelo-plugins#v1.1.9`. Tags are never moved or deleted.

Using the Claude app instead? You do not need this plugin. Add https://gruvelo.com/mcp as a custom connector under Customize, then Connectors.

Each plugin README has the commands, the sign-in and whether start recall is on.

Documentation: https://gruvelo.com/docs/claude-code/ (Claude Code).

Agents can read https://gruvelo.com/llms.txt for the full list of Gruvelo pages in Markdown.

This repository is generated from the Gruvelo source. Do not edit it by hand.

## Licence

The plugin files in this repository are released under the MIT licence (see LICENSE). The Gruvelo service itself is not covered by it.
