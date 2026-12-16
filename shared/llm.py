"""One OpenAI-compatible chat client, shared by the API and the worker.

Configured only by base URL, API key, model and timeout. Calls ask for JSON,
validate against a schema, retry once on invalid output, and report usage
through an optional callback so both services log tokens and latency.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

import jsonschema


class LLMError(RuntimeError):
    """The provider failed or returned something invalid for the schema."""


MAX_RESPONSE_BYTES = 8 * 1024 * 1024

# A context window is a memory decision, not a capability one: qwen3:4b is
# 3.88 GB resident at 8,192 tokens and 12.56 GB at its full 65,536. Clipdesk's
# calls need a few thousand tokens, so each job kind gets the smallest window
# that still holds its real prompt and reply. Unknown kinds fall back to the
# configured `ollama_num_ctx`, so an unrecognised call keeps today's behaviour.
# Measured 2026-12-05; tune with scripts/bench_context.py.
CONTEXT_BUDGETS: dict[str, int] = {
    "warmup": 4096,
    "vlm": 4096,
    "vision": 4096,
    "query": 8192,
    "plan": 8192,
    "extract": 8192,
    "classify": 8192,
    "premise_tournament": 8192,
    "topic_candidates": 4096,
    "scoring": 8192,
    "local_scoring": 8192,
    "clip_setup": 8192,
    "ideate": 8192,
    "develop": 8192,
    "creative": 8192,
    "script": 16384,
    "narration": 16384,
    "production": 16384,
}


def task_num_ctx(kind: str | None, default: int | None = None) -> int | None:
    """The smallest measured context window for a job kind."""
    if kind:
        budget = CONTEXT_BUDGETS.get(str(kind).strip().lower())
        if budget:
            return int(budget)
    return default


class OpenAICompatibleLLM:
    provider = "openai"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: int = 60,
        log_usage=None,
        num_ctx: int | None = None,
        native_ollama: bool = False,
    ):
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key or ""
        self.model = model or ""
        self.timeout = timeout
        self._log_usage = log_usage
        self.last_usage: dict = {}
        # Ollama's OpenAI-compatible endpoint IGNORES `num_ctx` (measured
        # 2026-12-05: 8192 requested, 65,536 allocated, 12.56 GB resident). Only
        # the native `/api/chat` honours it, and the difference is the whole
        # usable memory of the machine: qwen3:4b is 12.56 GB at a 65,536-token
        # window and 3.88 GB at 8,192. A task-sized window is the difference
        # between "cannot run" and "runs".
        self.num_ctx = int(num_ctx) if num_ctx and int(num_ctx) > 0 else None
        self.native_ollama = bool(native_ollama)

    def _report(self, kind, started, fallback, prompt_tokens=0, completion_tokens=0,
                model: str | None = None, attempts=1, prompt_chars=0,
                completion_chars=0, validation_ms=0):
        self.last_usage = {
            "provider": self.provider,
            "model": model or self.model,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "latency_ms": int((time.monotonic() - started) * 1000),
            # Instrumentation for the latency investigation: how many provider
            # attempts, how much text went in and came out, and what validation
            # cost. `latency_ms` alone could not tell a slow prompt from a slow
            # generation.
            "attempts": attempts,
            "prompt_chars": prompt_chars,
            "completion_chars": completion_chars,
            "validation_ms": validation_ms,
        }
        if self._log_usage is not None:
            self._log_usage(
                kind=kind,
                provider=self.provider,
                model=self.model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=self.last_usage["latency_ms"],
                fallback=fallback,
            )

    def _post(self, messages: list[dict], model: str | None = None,
              max_tokens: int | None = None,
              think: bool | None = None,
              timeout: float | None = None,
              kind: str | None = None,
              json_mode: bool = True) -> dict:
        limit = float(self.timeout if timeout is None else timeout)
        if self.native_ollama:
            return self._post_ollama(messages, model=model, max_tokens=max_tokens,
                                      think=think, limit=limit, kind=kind,
                                      json_mode=json_mode)
        body = {
            "model": model or self.model,
            "messages": messages,
            "temperature": 0,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        # A bounded reply stops a model that keeps explaining from consuming
        # the whole run budget; `think: false` is the equivalent for reasoning
        # models, which otherwise spend hundreds of hidden tokens per premise.
        if max_tokens:
            body["max_tokens"] = int(max_tokens)
        if think is False:
            body["think"] = False
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )
        try:
            deadline = time.monotonic() + limit
            with urllib.request.urlopen(req, timeout=limit) as resp:
                # A streaming provider that trickles bytes slower than the
                # socket timeout would never trip it: the per-read timer resets
                # on every chunk. Bound the whole call instead, so a run cannot
                # silently outlive its budget.
                chunks: list[bytes] = []
                total = 0
                while True:
                    if time.monotonic() > deadline:
                        raise LLMError(f"LLM timed out after {limit:.0f}s")
                    chunk = resp.read1(65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
                    total += len(chunk)
                    if total > MAX_RESPONSE_BYTES:
                        raise LLMError("LLM response too large")
                return self._decode(chunks)
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:500].decode(errors="replace")
            raise LLMError(f"LLM HTTP {exc.code}: {detail}") from None
        except urllib.error.URLError as exc:
            raise LLMError(f"LLM unreachable: {exc.reason}") from None
        except TimeoutError as exc:
            # socket.timeout / TimeoutError is not a URLError; wrap it so the
            # caller sees one honest failure type instead of an uncaught error.
            raise LLMError(f"LLM timed out after {limit:.0f}s") from exc
        except (OSError, EOFError) as exc:
            # A reset or broken socket escapes the socket layer raw on a loaded
            # host (measured 2026-12-05: ConnectionResetError / BrokenPipeError
            # reached callers instead of LLMError). One honest failure type.
            raise LLMError(f"LLM unreachable: {exc}") from exc

    @staticmethod
    def _decode(chunks: list[bytes]) -> dict:
        """Parse a provider reply, reporting bad payloads as LLM failures."""
        try:
            return json.loads(b"".join(chunks).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise LLMError(f"LLM returned invalid JSON: {exc}") from exc

    def _post_ollama(self, messages: list[dict], model: str | None = None,
                     max_tokens: int | None = None, think: bool | None = None,
                     limit: float = 60.0, kind: str | None = None,
                     json_mode: bool = True) -> dict:
        """Native `/api/chat`, the only path that honours a context window.

        The reply is normalised to the OpenAI shape so ``_parse`` and the usage
        instrumentation downstream do not care which endpoint answered.
        """
        options: dict = {}
        ctx = task_num_ctx(kind, self.num_ctx)
        if ctx:
            options["num_ctx"] = int(ctx)
        if max_tokens:
            options["num_predict"] = int(max_tokens)
        body: dict = {
            "model": model or self.model,
            "messages": messages,
            "stream": False,
            "temperature": 0,
        }
        if json_mode:
            body["format"] = "json"
        if options:
            body["options"] = options
        if think is not None:
            body["think"] = bool(think)
        base = self.base_url[:-3] if self.base_url.endswith("/v1") else self.base_url
        req = urllib.request.Request(
            base + "/api/chat",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            deadline = time.monotonic() + limit
            with urllib.request.urlopen(req, timeout=limit) as resp:
                chunks: list[bytes] = []
                total = 0
                while True:
                    if time.monotonic() > deadline:
                        raise LLMError(f"LLM timed out after {limit:.0f}s")
                    chunk = resp.read1(65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
                    total += len(chunk)
                    if total > MAX_RESPONSE_BYTES:
                        raise LLMError("LLM response too large")
                data = self._decode(chunks)
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:500].decode(errors="replace")
            raise LLMError(f"LLM HTTP {exc.code}: {detail}") from None
        except urllib.error.URLError as exc:
            raise LLMError(f"LLM unreachable: {exc.reason}") from None
        except TimeoutError as exc:
            raise LLMError(f"LLM timed out after {limit:.0f}s") from exc
        except (OSError, EOFError) as exc:
            raise LLMError(f"LLM unreachable: {exc}") from exc
        message = (data.get("message") or {})
        return {
            "choices": [{"message": {"content": message.get("content") or ""}}],
            "usage": {"prompt_tokens": data.get("prompt_eval_count") or 0,
                      "completion_tokens": data.get("eval_count") or 0},
        }

    @staticmethod
    def _parse(data: dict):
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("LLM returned no message content") from exc
        text = text.strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise LLMError(f"LLM returned invalid JSON: {exc}") from exc

    def complete_json(self, system: str, user: str, schema: dict | None = None,
                      kind: str | None = None, model: str | None = None,
                      max_tokens: int | None = None,
                      think: bool | None = None,
                      timeout: float | None = None) -> dict:
        prompt = f"{system}\n\n{user}\n\nReturn JSON only."
        if schema:
            prompt += f"\nSchema: {json.dumps(schema)}"

        # The whole-call budget is a parameter, never a mutation of the shared
        # client: concurrent runs (a research job and a manual rewrite) each
        # bound their own calls, and a shared `self.timeout` made one thread's
        # deadline another thread's timeout (measured 2026-12-06: a 360 s
        # treatment timed out at 169 s because another run had set the field).
        budget = float(self.timeout if timeout is None
                       else min(float(self.timeout), float(timeout)))
        started = time.monotonic()
        last_error: Exception | None = None
        attempts = 0
        validation_ms = 0
        usage: dict = {}
        for attempt in range(2):  # one retry on invalid output
            # One budget for the whole call, not per attempt: a stalled provider
            # must not turn a bounded call into two bounded calls (measured
            # 2026-12-05, a 900 s timeout held a run open for 14+ minutes
            # waiting on a reply that never came).
            remaining = budget - (time.monotonic() - started)
            if attempt > 0 and remaining <= 1:
                break
            attempts = attempt + 1
            messages = [
                {"role": "system", "content": system},
                {"role": "user", "content": user if attempt == 0 else prompt},
            ]
            if attempt == 1:
                messages.append(
                    {"role": "user", "content": "Your last answer was not valid JSON for the schema. Return only valid JSON."}
                )
            try:
                data = self._post(messages, model=model, max_tokens=max_tokens,
                                  think=think,
                                  timeout=(budget if attempt == 0 else remaining),
                                  kind=kind)
                parsed = self._parse(data)
                if schema is not None:
                    # A chat model occasionally returns a bare array for a
                    # schema that wraps it in one required property; the remote
                    # worker normalises this already, so the local client must
                    # not discard a real outline ("no valid script outline").
                    if (isinstance(parsed, list)
                            and schema.get("type") == "object"
                            and len(schema.get("required") or []) == 1):
                        parsed = {schema["required"][0]: parsed}
                    checked = time.monotonic()
                    jsonschema.validate(parsed, schema)
                    validation_ms += int((time.monotonic() - checked) * 1000)
                elif not isinstance(parsed, dict):
                    raise LLMError("LLM returned JSON that is not an object")
                usage = data.get("usage") or {}
                self._report(
                    kind, started, False,
                    int(usage.get("prompt_tokens") or 0),
                    int(usage.get("completion_tokens") or 0),
                    model=model,
                    attempts=attempts,
                    prompt_chars=len(prompt),
                    completion_chars=len(json.dumps(parsed)),
                    validation_ms=validation_ms,
                )
                return parsed
            except LLMError as exc:
                last_error = exc
            except jsonschema.ValidationError as exc:
                last_error = LLMError(f"schema mismatch: {exc.message}")
        self._report(kind, started, True, attempts=attempts,
                     prompt_chars=len(prompt))
        raise last_error or LLMError("LLM call failed")

    def complete_text(self, system: str, user: str, kind: str | None = None,
                      model: str | None = None, max_tokens: int | None = None,
                      think: bool | None = None,
                      timeout: float | None = None) -> str:
        """A plain completion for artifacts that are not JSON (a demonstration
        page, a narration pass). The provider is not asked for JSON, so a model
        can return the raw artifact instead of a short JSON wrapper."""
        budget = float(self.timeout if timeout is None
                       else min(float(self.timeout), float(timeout)))
        started = time.monotonic()
        attempts = 0
        last_error: Exception | None = None
        for attempt in range(2):
            attempts = attempt + 1
            try:
                data = self._post(
                    [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
                    model=model, max_tokens=max_tokens, think=think,
                    timeout=budget, kind=kind, json_mode=False)
                text = ((data.get("choices") or [{}])[0]
                        .get("message", {}).get("content") or "").strip()
                if not text:
                    last_error = LLMError("LLM returned an empty reply")
                    continue
                usage = data.get("usage") or {}
                self._report(
                    kind, started, False,
                    int(usage.get("prompt_tokens") or 0),
                    int(usage.get("completion_tokens") or 0),
                    model=model, attempts=attempts,
                    prompt_chars=len(user), completion_chars=len(text),
                )
                return text
            except LLMError as exc:
                last_error = exc
        self._report(kind, started, True, attempts=attempts,
                     prompt_chars=len(user))
        raise last_error or LLMError("LLM call failed")
