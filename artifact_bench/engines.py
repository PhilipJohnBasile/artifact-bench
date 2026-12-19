"""One-shot text generation across standard model APIs. No engine tool execution."""
import ipaddress
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit, urlunsplit
from urllib.request import (
    HTTPRedirectHandler, ProxyHandler, Request, build_opener
)

from .store import Invalid, KINDS, MAX_CONTENT, clean

ENGINES = ("openai-chat", "openai-responses", "anthropic", "gemini", "ollama")
RESPONSE_LIMIT = 8_000_000

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise Invalid("Engine returned a redirect. Configure the exact API base URL instead.")

def base_info(base):
    parts = urlsplit(base)
    host = parts.hostname
    if not host or parts.username or parts.password or parts.query or parts.fragment:
        raise Invalid("Use an API base URL without credentials, query parameters, or a fragment.")
    try:
        loopback = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = host == "localhost"
    if parts.scheme != "https" and not (parts.scheme == "http" and loopback):
        raise Invalid("Use HTTPS for remote engines; plain HTTP is allowed only for loopback.")
    if parts.port == 0:
        raise Invalid("Use a valid API port.")
    return parts, loopback

def endpoint(base, suffix):
    parts, local = base_info(base)
    return urlunsplit(parts._replace(path=parts.path.rstrip("/") + suffix)), local

def safe_source(text, kind):
    if not isinstance(text, str):
        raise Invalid("The engine did not return a text artifact.")
    text = text.strip()
    fence = re.fullmatch(r"(`{3,}|~{3,})[a-zA-Z0-9_-]*[ \t]*\r?\n([\s\S]*?)\r?\n\1", text)
    if fence:
        text = fence[2].strip()
    if not text or len(text.encode("utf-8")) > MAX_CONTENT:
        raise Invalid("The artifact must be nonempty and at most 1 MB.")
    if kind == "html" and not re.match(r"(?is)^\s*(?:<!doctype\s+html\b|<!--|<[a-z][a-z0-9-]*(?:\s|/?>))", text):
        raise Invalid("Expected HTML source, not prose. Try another model or choose Markdown or text.")
    if kind == "html" and re.match(r"(?is)^<(?:think|thinking)\b", text):
        raise Invalid("The engine returned reasoning instead of an HTML artifact.")
    return text

def prompt_for(kind, prompt):
    prompt = clean(prompt, "Prompt", 32_000)
    if kind not in KINDS:
        raise Invalid("Choose HTML, Markdown, or text.")
    if kind == "html":
        system = ("Create a complete, self-contained HTML artifact. Return only HTML source. "
                  "Use inline CSS and JavaScript only; no external requests, remote assets, credentials, "
                  "or libraries. Do not include Markdown fences or explanatory prose.")
    elif kind == "markdown":
        system = "Create the requested artifact as Markdown. Return only the artifact source, without an outer code fence."
    else:
        system = "Create the requested artifact as plain text. Return only its content."
    return system, prompt

def make_request(engine, base, model, kind, prompt, max_tokens, key=None, chat_token_field="max_tokens"):
    if engine not in ENGINES:
        raise Invalid("Unknown engine protocol.")
    model = clean(model, "Model identifier", 240)
    if not 1 <= max_tokens <= 32768:
        raise Invalid("The output cap must be between 1 and 32768 tokens.")
    system, prompt = prompt_for(kind, prompt)
    headers = {"Content-Type":"application/json","Accept":"application/json","User-Agent":"ArtifactBench/0.3"}
    if key and (not key.isascii() or not re.fullmatch(r"[!-~]{1,4096}", key)):
        raise Invalid("The selected credential must be a nonempty ASCII token.")
    messages = [{"role":"system","content":system},{"role":"user","content":prompt}]
    if engine == "openai-chat":
        if chat_token_field not in {"max_tokens", "max_completion_tokens"}:
            raise Invalid("Unknown Chat Completions token-limit field.")
        suffix, body = "/chat/completions", {"model":model,"messages":messages,"stream":False,chat_token_field:max_tokens}
    elif engine == "openai-responses":
        suffix, body = "/responses", {"model":model,"instructions":system,"input":prompt,"stream":False,
                                       "max_output_tokens":max_tokens,"store":False}
    elif engine == "anthropic":
        suffix, body = "/messages", {"model":model,"system":system,"messages":[messages[1]],"max_tokens":max_tokens}
        headers["anthropic-version"] = "2023-06-01"
    elif engine == "gemini":
        model = model.removeprefix("models/")
        if not re.fullmatch(r"[A-Za-z0-9._-]+", model):
            raise Invalid("Use a Gemini base model ID without a path.")
        suffix = "/models/" + quote(model, safe="") + ":generateContent"
        body = {"systemInstruction":{"parts":[{"text": system}]},
                "contents":[{"role":"user","parts":[{"text":prompt}]}],
                "generationConfig":{"maxOutputTokens":max_tokens}}
    else:
        suffix, body = "/api/chat", {"model":model,"messages":messages,"stream":False,
                                    "options":{"num_predict":max_tokens}}
    if key:
        if engine == "anthropic":
            headers["x-api-key"] = key
        elif engine == "gemini":
            headers["x-goog-api-key"] = key
        else:
            headers["Authorization"] = "Bearer " + key
    url, local = endpoint(base, suffix)
    return Request(url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                   headers=headers, method="POST"), local

def result_text(engine, data, kind):
    def text_parts(parts, allowed=("text",)):
        return "\n".join(p.get("text", "") for p in parts
                         if isinstance(p, dict) and p.get("type") in allowed and isinstance(p.get("text"), str))
    try:
        if engine == "openai-chat":
            choice = data["choices"][0]
            if choice.get("finish_reason") in {"length","content_filter","tool_calls","function_call"}:
                raise Invalid("The engine stopped before returning a complete artifact.")
            result = choice["message"]["content"]
            if isinstance(result, list):
                result = text_parts(result)
        elif engine == "openai-responses":
            if data.get("status") != "completed":
                raise Invalid("The Responses API did not return a completed artifact.")
            result = "\n".join(text_parts(item.get("content", []), ("output_text",))
                               for item in data["output"] if item.get("type") == "message"
                               and item.get("role") == "assistant")
        elif engine == "anthropic":
            if data.get("stop_reason") not in {"end_turn","stop_sequence",None}:
                raise Invalid("Claude did not return a complete text artifact.")
            result = text_parts(data["content"])
        elif engine == "gemini":
            first = data["candidates"][0]
            if first.get("finishReason") not in {"STOP",None}:
                raise Invalid("Gemini did not return a complete text artifact.")
            result = "\n".join(x["text"] for x in first["content"]["parts"]
                               if isinstance(x.get("text"), str) and not x.get("thought"))
        else:
            if data.get("done") is not True or data.get("done_reason") in {"length","tool_calls"}:
                raise Invalid("Ollama did not return a complete text artifact.")
            result = data["message"]["content"]
    except (KeyError, TypeError, IndexError, AttributeError):
        raise Invalid("The engine response did not contain usable text in the selected protocol.") from None
    return safe_source(result, kind)

def generate(engine, base, model, kind, prompt, max_tokens, timeout, key_env=None, chat_token_field="max_tokens"):
    if not 1 <= timeout <= 600:
        raise Invalid("Timeout must be between 1 and 600 seconds.")
    key = None
    if key_env is not None:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", key_env):
            raise Invalid("Pass an environment variable name, not a key value.")
        key = os.environ.get(key_env)
        if not key:
            raise Invalid("The selected environment variable is not set.")
    request, local = make_request(engine, base, model, kind, prompt, max_tokens, key, chat_token_field)
    opener = build_opener(NoRedirect(), *([ProxyHandler({})] if local else []))
    try:
        with opener.open(request, timeout=timeout) as response:
            data = response.read(RESPONSE_LIMIT + 1)
            if len(data) > RESPONSE_LIMIT:
                raise Invalid("The model response exceeded the response limit.")
            decoded = json.loads(data.decode("utf-8"))
    except HTTPError as exc:
        code = exc.code
        exc.close()
        raise Invalid(f"Engine returned HTTP {code}. Check the endpoint, model and credentials.") from None
    except (URLError, TimeoutError):
        raise Invalid("The configured engine was unreachable or timed out.") from None
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise Invalid("The engine returned unexpected or invalid JSON.") from None
    return result_text(engine, decoded, kind)
