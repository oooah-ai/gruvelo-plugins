# Gruvelo for Claude Code

Ask Claude about your company documents, Gmail and ClickUp, with answers that cite the document they came from.

Using the Claude app on the web or desktop? You do not need this plugin. Open Customize, then Connectors, click Add, choose Add custom connector, enter a name and paste https://gruvelo.com/mcp. On a Team or Enterprise plan an owner adds it first under Organization settings, then Connectors, and everyone else clicks Connect on it. The skills come with the connector.

## Install

1. In Claude Code, type `/plugin marketplace add <marketplace>` and press Enter. Gruvelo gives you the marketplace address.
2. Type `/plugin install gruvelo-knowledge@<marketplace-name>` and press Enter, then choose Install for you (user scope). If Claude Code says to run `/reload-plugins`, do that.
3. Type `/mcp`, select the Gruvelo server (shown as a plugin server named gruvelo-company-knowledge) and sign in from its menu. Your browser opens. Sign in to Gruvelo, pick your organisation and approve access.
4. Ask something, for example: What changed in our documents this week?

That is all. The plugin adds the Gruvelo connector for you, and a short note at the start of every session that tells Claude when to use it. It does not edit any of your files.

## Commands

- `/gruvelo-knowledge:readiness` shows where knowledge review stands.
- `/gruvelo-knowledge:triage` lists what still needs a person to decide.
- `/gruvelo-knowledge:discover` finds workspace terms worth adding to the glossary.
- `/gruvelo-knowledge:judge` gives blind, cited AI judgements on items awaiting review.
- `/gruvelo-knowledge:verify` checks how well search answers held-out questions.

## If something is not working

- Claude says Gruvelo needs a sign-in: type `/mcp`, select the Gruvelo server and sign in again from its menu.
- Claude finds nothing you know exists: the document may not be imported yet. Import it in Gruvelo, then ask again.
- Nothing from Gruvelo appears at all: type `/plugin` and check that gruvelo-knowledge is enabled.

## Optional: remember decisions automatically

Skip this unless you want Claude to save decisions, fixes and lessons from your sessions as notes. It needs a one-time step in a terminal, because the background process that writes notes cannot use the plugin sign-in. Run these two commands:

    claude mcp add --scope user --transport http --client-id 4b89b7c1-79a3-4b6a-b964-1e1ee48ecfbb --callback-port 53871 gruvelo-company-knowledge https://gruvelo.com/mcp
    claude mcp login gruvelo-company-knowledge

If the sign-in says the callback port is busy, free it or run the first command again with one of these ports instead: 53872, 53873.

Then type `/gruvelo-knowledge:capture` to choose which sessions are captured. If notes are not being saved, ~/.config/gruvelo/capture.log records why.

## For maintainers

Generated from knowledge-skills/. Memory capture runs on the SessionEnd, PreCompact and Stop hooks, with a filter on save_notes. One SessionStart hook adds context, and another loads recent notes on startup and resume. Edit the source, not this file.
