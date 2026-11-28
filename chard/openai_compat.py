"""Any AI service that speaks the OpenAI chat API, for the characters' words: OpenAI itself,
Google's Gemini, OpenRouter (hundreds of models), Ollama or LM Studio on your own computer, and
the many others that copied the same API. Standard library only: nothing to install.

It is shaped like the Anthropic client that chard/brain.py was written for (`client.beta.
messages.create(...)` and `.stream(...)`, the same replies), so the Brain is the same Brain
whichever service answers: what it asks, how its first word is heard early, what it makes of
a refusal. What is asked only of Anthropic's service (marking the standing instructions to be
kept, a fallback model on a refusal, an effort level) is left out of what is sent (many of these
services keep repeated instructions on their own); a request for no reply at all (getting ready, max_tokens 0) is not sent.

Errors carry the names the Brain already knows ("AuthenticationError" turns it off; a bad
request is not tried that way again), so nothing in brain.py needs to know which service it is.
"""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from types import SimpleNamespace


class APIStatusError(Exception):
    def __init__(self, status, message):
        super().__init__(f"{status}: {message}")
        self.status_code = status


class AuthenticationError(APIStatusError):
    pass


class PermissionDeniedError(APIStatusError):
    pass


class BadRequestError(APIStatusError):
    pass


class NotFoundError(APIStatusError):
    pass


class RateLimitError(APIStatusError):
    pass


ERRORS = {400: BadRequestError, 401: AuthenticationError, 403: PermissionDeniedError, 404: NotFoundError,
          422: BadRequestError, 429: RateLimitError}


def failed(status, body: bytes) -> APIStatusError:
    try:
        said = json.loads(body or b"{}")
        said = said[0] if isinstance(said, list) and said else said
        message = (said.get("error") or {}).get("message") if isinstance(said.get("error"), dict) else said.get("error")
    except (ValueError, AttributeError):
        message = None
    return ERRORS.get(status, APIStatusError)(status, str(message or body[:200].decode("utf-8", "replace")))


def _text(blocks) -> str:
    if isinstance(blocks, str):
        return blocks
    return "".join(b.get("text", "") for b in blocks or () if b.get("type") == "text")


def _content(blocks):
    """Anthropic content blocks as OpenAI message content: plain text when it is only words
    (which every server takes), a list of parts when there is a picture."""
    if isinstance(blocks, str):
        return blocks
    if not any(b.get("type") == "image" for b in blocks):
        return "\n\n".join(b["text"] for b in blocks if b.get("type") == "text")
    parts = []
    for b in blocks:
        if b.get("type") == "text":
            parts.append({"type": "text", "text": b["text"]})
        elif b.get("type") == "image":
            source = b.get("source") or {}
            data = source.get("data") or base64.b64encode(source.get("bytes", b"")).decode()
            parts.append({"type": "image_url", "image_url": {"url": f"data:{source.get('media_type', 'image/png')};base64,{data}"}})
    return parts


def _usage(raw):
    if not raw:
        return None
    cached = ((raw.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0
    return SimpleNamespace(input_tokens=max(0, (raw.get("prompt_tokens") or 0) - cached),
                           output_tokens=raw.get("completion_tokens") or 0,
                           cache_read_input_tokens=cached, cache_creation_input_tokens=0)


def _message(text, finish, refused=False, usage=None):
    stop = "refusal" if refused or finish == "content_filter" else "max_tokens" if finish == "length" else "end_turn"
    content = [SimpleNamespace(type="text", text=text)] if text else []
    return SimpleNamespace(content=content, stop_reason=stop, usage=usage)


class _Stream:
    """`with client.beta.messages.stream(...) as s:` → s.text_stream, then s.get_final_message()."""

    def __init__(self, client, body, timeout):
        self.client, self.body, self.timeout = client, body, timeout
        self.heard, self.finish, self.refused, self.usage, self.answer = [], None, False, None, None

    def __enter__(self):
        self.answer = self.client._open("/chat/completions", self.body, self.timeout)
        return self

    def __exit__(self, *exc):
        if self.answer is not None:
            self.answer.close()
        return False

    @property
    def text_stream(self):
        for raw in self.answer:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                event = json.loads(data)
            except ValueError:
                continue
            if event.get("error"):
                raise failed(500, data.encode())
            self.usage = _usage(event.get("usage")) or self.usage
            for choice in event.get("choices") or ():
                delta = choice.get("delta") or {}
                self.refused = self.refused or bool(delta.get("refusal"))
                self.finish = choice.get("finish_reason") or self.finish
                piece = delta.get("content")
                if piece:
                    self.heard.append(piece)
                    yield piece

    def get_final_message(self):
        for _ in self.text_stream:   # (whatever had not been read yet)
            pass
        return _message("".join(self.heard).strip(), self.finish, self.refused, self.usage)


class OpenAICompat:
    """client.beta.messages.create(**asked) / .stream(**asked), asked the Anthropic way."""

    def __init__(self, base_url: str, key: str = "", timeout: float = 30.0, tokens_field: str = "max_tokens",
                 headers: dict = None):
        self.base_url = base_url.rstrip("/")
        self.key, self.timeout, self.tokens_field = key, timeout, tokens_field
        self.headers = dict(headers or {})
        self.beta = self.messages = self   # (client.beta.messages.create, as the Anthropic client has it)

    def _open(self, path, body, timeout):
        headers = {"Content-Type": "application/json", **self.headers}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        request = urllib.request.Request(self.base_url + path, data=json.dumps(body).encode(), headers=headers, method="POST")
        try:
            return urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as e:
            raise failed(e.code, e.read()) from None

    def _body(self, asked: dict) -> dict:
        messages = [{"role": "system", "content": _text(asked.get("system"))}] if asked.get("system") else []
        for m in asked.get("messages", ()):
            messages.append({"role": m["role"], "content": _content(m["content"])})
        # (models that think before they answer spend part of the allowance on it: room for both)
        allowance = max(int(asked.get("max_tokens") or 1024) * 4, 1024)
        return {"model": asked["model"], "messages": messages, self.tokens_field: allowance}

    def create(self, **asked):
        if asked.get("max_tokens") == 0:   # (getting ready: these services keep nothing for next time)
            return _message("", "stop")
        timeout = asked.get("timeout") or self.timeout
        with self._open("/chat/completions", self._body(asked), timeout) as answer:
            data = json.loads(answer.read() or b"{}")
        choice = (data.get("choices") or [{}])[0]
        said = choice.get("message") or {}
        text = said.get("content")
        if isinstance(text, list):
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
        return _message((text or "").strip(), choice.get("finish_reason"), bool(said.get("refusal")), _usage(data.get("usage")))

    def stream(self, **asked):
        return _Stream(self, dict(self._body(asked), stream=True), asked.get("timeout") or self.timeout)

    def models(self, timeout: float = 15.0) -> list:
        """The names of the models this key may use, as the service lists them."""
        headers = dict(self.headers, **({"Authorization": f"Bearer {self.key}"} if self.key else {}))
        request = urllib.request.Request(self.base_url + "/models", headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as answer:
                data = json.loads(answer.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise failed(e.code, e.read()) from None
        rows = data.get("data") if isinstance(data, dict) else data
        names = [r.get("id") or r.get("name") for r in rows or () if isinstance(r, dict)]
        return sorted({n.removeprefix("models/") for n in names if n})
