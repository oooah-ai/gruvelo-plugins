# Gruvelo plugins for Claude Code

This marketplace carries the Gruvelo knowledge plugin. It adds the Gruvelo connector and a short note at the start of each session that tells Claude when to use it. It edits none of your files.

## Install

1. In Claude Code, type `/plugin marketplace add oooah-ai/gruvelo-plugins` and press Enter.
2. Type `/plugin install gruvelo-knowledge@gruvelo` and press Enter, then choose Install for you.
3. Type `/mcp`, select the Gruvelo server and sign in from its menu.

Every release is tagged `v<version>`, and `main` only ever moves to a tagged release. To stay on one release, add the marketplace with its tag, for example `/plugin marketplace add oooah-ai/gruvelo-plugins#v1.1.9`. Tags are never moved or deleted.

Using the Claude app instead? You do not need this plugin. Add https://gruvelo.com/mcp as a custom connector under Customize, then Connectors.

The plugin README has the commands and the optional Memory capture sign-in.

Documentation: https://gruvelo.com/docs/claude-code/

Agents can read https://gruvelo.com/llms.txt for the full list of Gruvelo pages in Markdown.

This repository is generated from the Gruvelo source. Do not edit it by hand.

## Licence

The plugin files in this repository are released under the MIT licence (see LICENSE). The Gruvelo service itself is not covered by it.
