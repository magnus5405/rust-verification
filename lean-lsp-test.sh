#!/bin/bash

# 2) Initialize MCP session, then call lean_diagnostic_messages
MCP_URL="http://127.0.0.1:3000/mcp"

INIT_HEADERS=$(mktemp)
curl -sS --no-buffer -D "$INIT_HEADERS" \
  -X POST "$MCP_URL" \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  --data '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"1.0"}}}'

SESSION_ID=$(awk 'BEGIN{IGNORECASE=1} /^mcp-session-id:/ {gsub("\r","",$2); print $2}' "$INIT_HEADERS")

curl -sS --no-buffer \
  -X POST "$MCP_URL" \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H "Mcp-Session-Id: $SESSION_ID" \
  --data '{"jsonrpc":"2.0","method":"notifications/initialized"}'

# Example file_path below is from this repo's test project:
# [tests/test_project/DiagnosticTest.lean](tests/test_project/DiagnosticTest.lean)
curl -sS --no-buffer \
  -X POST "$MCP_URL" \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H "Mcp-Session-Id: $SESSION_ID" \
  --data '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"lean_diagnostic_messages","arguments":{"file_path":"/workspaces/rust-verification/benchmarks//aeneas/array-access/gpt-5.2-codex__xhigh/run_005/proofs/Code/Funs.lean"}}}'
