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
              timeout: float | None = None) -> dict:
        limit = float(self.timeout if timeout is None else timeout)
        if self.native_ollama:
            return self._post_ollama(messages, model=model, max_tokens=max_tokens,
                                      think=think, limit=limit)
        body = {
            "model": model or self.model,
            "messages": messages,
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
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
                return json.loads(b"".join(chunks).decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:500].decode(errors="replace")
            raise LLMError(f"LLM HTTP {exc.code}: {detail}") from None
        except urllib.error.URLError as exc:
            raise LLMError(f"LLM unreachable: {exc.reason}") from None
        except TimeoutError as exc:
            # socket.timeout / TimeoutError is not a URLError; wrap it so the
            # caller sees one honest failure type instead of an uncaught error.
            raise LLMError(f"LLM timed out after {limit:.0f}s") from exc

    def _post_ollama(self, messages: list[dict], model: str | None = None,
                     max_tokens: int | None = None, think: bool | None = None,
                     limit: float = 60.0) -> dict:
        """Native `/api/chat`, the only path that honours a context window.

        The reply is normalised to the OpenAI shape so ``_parse`` and the usage
        instrumentation downstream do not care which endpoint answered.
        """
        options: dict = {}
        if self.num_ctx:
            options["num_ctx"] = self.num_ctx
        if max_tokens:
            options["num_predict"] = int(max_tokens)
        body: dict = {
            "model": model or self.model,
            "messages": messages,
            "stream": False,
            "temperature": 0,
            "format": "json",
        }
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
                data = json.loads(b"".join(chunks).decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:500].decode(errors="replace")
            raise LLMError(f"LLM HTTP {exc.code}: {detail}") from None
        except urllib.error.URLError as exc:
            raise LLMError(f"LLM unreachable: {exc.reason}") from None
        except TimeoutError as exc:
            raise LLMError(f"LLM timed out after {limit:.0f}s") from exc
        message = (data.get("message") or {})
        return {
            "choices": [{"message": {"content": message.get("content") or ""}}],
            "usage": {"prompt_tokens": data.get("prompt_eval_count") or 0,
                      "completion_tokens": data.get("eval_count") or 0},
        }

    @staticmethod
    def _parse(data: dict) -> dict:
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
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise LLMError(f"LLM returned invalid JSON: {exc}") from exc
        if not isinstance(parsed, dict):
            raise LLMError("LLM returned JSON that is not an object")
        return parsed

    def complete_json(self, system: str, user: str, schema: dict | None = None,
                      kind: str | None = None, model: str | None = None,
                      max_tokens: int | None = None,
                      think: bool | None = None) -> dict:
        prompt = f"{system}\n\n{user}\n\nReturn JSON only."
        if schema:
            prompt += f"\nSchema: {json.dumps(schema)}"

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
            remaining = float(self.timeout) - (time.monotonic() - started)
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
                                  timeout=(None if attempt == 0 else remaining))
                parsed = self._parse(data)
                if schema is not None:
                    checked = time.monotonic()
                    jsonschema.validate(parsed, schema)
                    validation_ms += int((time.monotonic() - checked) * 1000)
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
