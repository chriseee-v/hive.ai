# Blueprints — step-by-step

Backend: `/api/blueprints*`. Blueprints are data-driven JSON plans (v1 graph or v2
with zones/boxes/parts, flows and views).

## List / read
1. `blueprint_list` → saved documents with validity and node counts.
2. `api_get` with `/api/blueprints/<key>` for one document.

## Create from a template
1. `blueprint_template` with `{"name":"architecture|flow|rollout"}`.
2. Fill in the TODOs, change `key` and `title`. Never write coordinates.
3. `blueprint_post` with `{"document":{...}}`. The server lints and returns every
   problem at once; fix them and post again.

## Status dots
`blueprint_status` with `{"key":"...","node":"...","status":"planned|building|tested|live"}`.

The MCP tool `blueprint_post/status/list/get/rules` (separate stdio server in
`tools/blueprint-mcp.py`) is an alternative for external chat clients.
