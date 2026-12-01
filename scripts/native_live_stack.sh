#!/usr/bin/env bash
# Native stack pointed at the local Ollama model (real generation, no paid API).
# Heavy inference is serialized: run one journey at a time.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

export DATABASE_URL="${DATABASE_URL:-postgresql://clipdesk:clipdesk@localhost:15432/clipdesk_test}"
export DATABASE_URL_DIRECT="$DATABASE_URL"
export DEV_AUTH_ENABLED=true
export APP_ENV=development
export LLM_PROVIDER=openai
export LLM_BASE_URL=http://127.0.0.1:11434/v1
export LLM_API_KEY=ollama
export LLM_MODEL="${LLM_MODEL:-qwen2.5-coder:14b}"
export SCRIPT_MODEL="${SCRIPT_MODEL:-qwen2.5-coder-16k:latest}"
# Creative concept generation is routed separately: measured on this hardware,
# the 14B coding model copied evidence titles into generic subjects, while the
# larger model produced filmable concepts. Override to route everything to one.
export CREATIVE_MODEL="${CREATIVE_MODEL:-qwen3.8:27b-mlx}"
export RESEARCH_EVIDENCE_LIMIT="${RESEARCH_EVIDENCE_LIMIT:-14}"
export SCRIPT_LIMIT="${SCRIPT_LIMIT:-3}"
export LLM_TIMEOUT="${LLM_TIMEOUT:-600}"
export RATE_LIMIT_REQUESTS=100000
export RATE_LIMIT_AUTH=100000
export MLX_WHISPER_URL=http://127.0.0.1:8798
export MODEL_BRIDGE_URL=http://127.0.0.1:8798
export OLLAMA_URL=http://127.0.0.1:11434
export RELAY_CONTROL_URL=http://127.0.0.1:19997
export RELAY_RECORDINGS_DIR="$ROOT/relay-recordings"
mkdir -p "$RELAY_RECORDINGS_DIR"

bash scripts/native_test_stack.sh
echo "Live native stack ready: model=$LLM_MODEL script_model=$SCRIPT_MODEL"
echo "Run: .venv/bin/python scripts/live_creator_journey.py --topic 'Software productivity'"
