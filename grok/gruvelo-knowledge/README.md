# Gruvelo for Grok Build

Ask Grok Build about your company documents, Gmail and ClickUp, with answers that cite the document they came from.

## Install

1. In a terminal, run `grok plugin marketplace add oooah-ai/gruvelo-plugins`.
2. Run `grok plugin install gruvelo-knowledge@gruvelo`.

## Sign in

    grok mcp login gruvelo-company-knowledge

Then ask something, for example: What changed in our documents this week?

## Commands

Each skill is also a command: readiness, triage, discover, judge, verify, capture and remember. Run capture to choose which sessions are saved as notes.

## Memory

Memory capture saves decisions, fixes and lessons from your Grok Build sessions as notes. It runs when a session ends, before the conversation is compacted and when Grok Build stops, and it filters what is saved. Start recall is on: a short list of recent notes is loaded when a session starts or resumes.

This plugin uses its own Gruvelo connection for Grok Build, separate from the one your other apps use. It edits none of your files.

## For maintainers

Generated from knowledge-skills/. Edit the source, not this file.
