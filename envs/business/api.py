"""Zero-dependency OpenAI-compatible Chat Completions client (SSE, keep-alive pool,
Anthropic rolling prompt cache, 400 auto-negotiation, 429 cooldown & retries).
"""
from __future__ import annotations

import http.client
import json
import os
import random
import re
import socket
import ssl
import threading
import time
import urllib.parse
from pathlib import Path

DEFAULT_BASE_URL = 'https://api.openai.com/v1'
DEFAULT_IDLE_TIMEOUT = 45
DEFAULT_TOTAL_TIMEOUT = 600
RETRYABLE_STATUS = frozenset({408, 409, 429, 500, 502, 503, 504, 520, 522, 524, 529})

_LOCK = threading.Lock()
_CAPS: dict[tuple[str, str], dict] = {}
_POOL: dict[tuple[str, str, int], list] = {}
_COOLDOWN: dict[tuple[str, str], float] = {}


class FatalAPIError(RuntimeError):
    """Non-retryable auth, credit, or invalid-model error."""


def reset_runtime_caches() -> None:
    with _LOCK:
        _CAPS.clear()
        _COOLDOWN.clear()


def chat_completions_url(base_url: str | None) -> str:
    base = (base_url or DEFAULT_BASE_URL).strip().rstrip('/')
    return base if base.endswith('/chat/completions') else f'{base}/chat/completions'


def resolve_api_key(args=None) -> str:
    key = (getattr(args, 'api_key', None) or '').strip() if args else ''
    if not key and args and getattr(args, 'api_key_file', None):
        key = Path(args.api_key_file).read_text(encoding='utf-8').strip()
    return key or (os.environ.get('OPENAI_API_KEY') or os.environ.get('OPENROUTER_API_KEY') or '').strip()


def parse_extra_headers(items) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in items or ():
        k, sep, v = raw.partition(':')
        if not sep:
            raise ValueError(f'Header must use "Key: Value": {raw!r}')
        out[k.strip()] = v.strip()
    return out


def extract_decision(text: str) -> dict:
    raw = (text or '').strip()
    for cand in [raw] + re.findall(r'```(?:json)?\s*(\{.*?\})\s*```', raw, re.S):
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
    dec = json.JSONDecoder()
    for i, ch in enumerate(raw):
        if ch == '{':
            try:
                obj, _ = dec.raw_decode(raw, i)
                if isinstance(obj, dict):
                    return obj
            except json.JSONDecodeError:
                pass
    raise ValueError(f'No JSON object in response: {raw[:160]!r}')


def _is_fatal(status: int, body: str) -> bool:
    if status in (401, 402, 403):
        return True
    low = body.lower()
    return status in (400, 404) and any(t in low for t in ('invalid_api_key', 'user not found', 'model_not_found', 'not a valid model', 'insufficient_quota', 'insufficient credits'))


def _negotiate_400(caps: dict, body: str) -> bool:
    low, changed = body.lower(), False
    if ('json_schema' in low or 'response_format' in low) and caps.get('rf') != 'none':
        caps['rf'] = 'json_object' if ('json_schema' in low and caps.get('rf', 'json_schema') == 'json_schema') else 'none'
        changed = True
    for tok, flag in (('stream_options', 'no_stream_opts'), ('cache_control', 'no_cache'),
                      ('reasoning', 'no_reasoning'), ('temperature', 'no_temp'), ('max_completion_tokens', 'use_mct')):
        if tok in low and not caps.get(flag):
            caps[flag] = True
            changed = True
    if 'stream' in low and 'unsupported' in low and not caps.get('no_stream'):
        caps['no_stream'] = True
        changed = True
    return changed


def _format_user_content(prompt, *, use_cache: bool):
    if isinstance(prompt, str):
        return prompt
    if not isinstance(prompt, dict) or not use_cache:
        return json.dumps(prompt, ensure_ascii=False)
    live_keys = ('events', 'new_events', 'shift', 'budget', 'cash', 'state', 'portfolio_context', 'hq_summary')
    blocks = [{'type': 'text', 'text': json.dumps({k: v for k, v in prompt.items() if k not in live_keys}, ensure_ascii=False), 'cache_control': {'type': 'ephemeral'}}]
    if prompt.get('events'):
        blocks.append({'type': 'text', 'text': json.dumps({'events': prompt['events']}, ensure_ascii=False), 'cache_control': {'type': 'ephemeral'}})
    live = {k: prompt[k] for k in live_keys[1:] if k in prompt}
    if live:
        blocks.append({'type': 'text', 'text': json.dumps(live, ensure_ascii=False)})
    return blocks


def _borrow_conn(scheme: str, host: str, port: int, timeout: float):
    with _LOCK:
        bucket = _POOL.get((scheme, host, port))
        if bucket:
            c = bucket.pop()
            c.timeout = timeout
            return c
    return (http.client.HTTPSConnection(host, port, timeout=timeout, context=ssl.create_default_context())
            if scheme == 'https' else http.client.HTTPConnection(host, port, timeout=timeout))


def _return_conn(scheme: str, host: str, port: int, conn) -> None:
    with _LOCK:
        bucket = _POOL.setdefault((scheme, host, port), [])
        if len(bucket) < 128:
            bucket.append(conn)
            return
    conn.close()


def _read_sse(resp, *, idle_timeout: float, deadline: float, stop_event=None) -> tuple[str, dict, str | None]:
    sock = getattr(getattr(resp.fp, 'raw', None), '_sock', None)
    buf, chunks, usage, finish = b'', [], {}, None
    last_data = last_txt = time.monotonic()
    while True:
        if stop_event is not None and stop_event.is_set():
            raise InterruptedError('Cancelled')
        now = time.monotonic()
        if now >= deadline or now - last_data > idle_timeout or (not chunks and now - last_txt > max(40.0, idle_timeout)):
            raise TimeoutError('SSE stream timeout')
        if sock is not None:
            sock.settimeout(min(1.5, max(0.2, deadline - now)))
        try:
            part = resp.read1(8192) if hasattr(resp, 'read1') else resp.read(4096)
        except socket.timeout:
            continue
        if not part:
            break
        last_data = time.monotonic()
        buf += part
        while b'\n' in buf:
            raw_line, buf = buf.split(b'\n', 1)
            line = raw_line.decode('utf-8', errors='replace').strip()
            if not line.startswith('data:'):
                continue
            data = line[5:].strip()
            if data == '[DONE]':
                return ''.join(chunks), usage, finish
            try:
                evt = json.loads(data)
            except json.JSONDecodeError:
                continue
            if isinstance(evt.get('usage'), dict) and evt['usage']:
                usage = evt['usage']
            for ch in evt.get('choices') or ():
                txt = (ch.get('delta') or {}).get('content')
                if isinstance(txt, str) and txt:
                    chunks.append(txt)
                    last_txt = time.monotonic()
                if ch.get('finish_reason'):
                    finish = ch['finish_reason']
    return ''.join(chunks), usage, finish


def invoke_chat_completion(
    *, model: str, instructions: str, prompt, schema: dict | None = None, api_key: str = '',
    base_url: str | None = None, effort: str | None = None, temperature: float | None = None,
    max_tokens: int | None = None, response_format: str = 'auto', max_retries: int = 6,
    idle_timeout: float = DEFAULT_IDLE_TIMEOUT, total_timeout: float = DEFAULT_TOTAL_TIMEOUT,
    extra_headers: dict[str, str] | None = None, concurrency_limiter=None, stop_event=None,
) -> dict:
    url = chat_completions_url(base_url)
    p = urllib.parse.urlsplit(url)
    scheme, host = p.scheme or 'https', p.hostname or 'api.openai.com'
    port, path = p.port or (443 if scheme == 'https' else 80), p.path + (f'?{p.query}' if p.query else '')
    cap_key, is_claude, deadline = (url, model), any(k in model.lower() for k in ('claude', 'anthropic')), time.monotonic() + total_timeout

    last_err: Exception | None = None
    for attempt in range(max_retries + 1):
        if stop_event is not None and stop_event.is_set():
            raise InterruptedError('Cancelled')
        with _LOCK:
            wait_s = _COOLDOWN.get(cap_key, 0.0) - time.monotonic()
            caps = dict(_CAPS.get(cap_key, {}))
        if wait_s > 0:
            time.sleep(min(wait_s, 15.0))

        use_cache = is_claude and not caps.get('no_cache')
        sys_msg = [{'type': 'text', 'text': instructions, 'cache_control': {'type': 'ephemeral'}}] if use_cache else instructions
        payload: dict = {'model': model, 'messages': [{'role': 'system', 'content': sys_msg}, {'role': 'user', 'content': _format_user_content(prompt, use_cache=use_cache)}]}
        rf = response_format if response_format != 'auto' else caps.get('rf', 'json_schema' if schema else 'none')
        if rf == 'json_schema' and schema:
            payload['response_format'] = {'type': 'json_schema', 'json_schema': {'name': 'decision', 'strict': True, 'schema': schema}}
        elif rf == 'json_object':
            payload['response_format'] = {'type': 'json_object'}
        if effort and effort != 'none' and not caps.get('no_reasoning'):
            payload['reasoning_effort'] = effort
        if temperature is not None and not caps.get('no_temp'):
            payload['temperature'] = temperature
        if max_tokens is not None:
            payload['max_completion_tokens' if caps.get('use_mct') else 'max_tokens'] = max_tokens
        stream = not caps.get('no_stream')
        if stream:
            payload['stream'] = True
            if not caps.get('no_stream_opts'):
                payload['stream_options'] = {'include_usage': True}

        headers = {'Content-Type': 'application/json', 'Accept': 'text/event-stream' if stream else 'application/json', **(extra_headers or {})}
        if api_key:
            headers['Authorization'] = f'Bearer {api_key}'

        conn, acquired = None, False
        try:
            if concurrency_limiter is not None:
                concurrency_limiter.acquire()
                acquired = True
            conn = _borrow_conn(scheme, host, port, min(idle_timeout, max(5.0, deadline - time.monotonic())))
            conn.request('POST', path, body=json.dumps(payload, ensure_ascii=False).encode('utf-8'), headers=headers)
            resp = conn.getresponse()
            if resp.status == 200 and 'text/event-stream' in (resp.getheader('Content-Type') or '').lower():
                text, usage, finish = _read_sse(resp, idle_timeout=idle_timeout, deadline=deadline, stop_event=stop_event)
                _return_conn(scheme, host, port, conn); conn = None
            else:
                raw = resp.read().decode('utf-8', errors='replace')
                if resp.status == 200:
                    _return_conn(scheme, host, port, conn); conn = None
                    d = json.loads(raw)
                    ch = (d.get('choices') or [{}])[0]
                    text, usage, finish = (ch.get('message') or {}).get('content') or '', d.get('usage') or {}, ch.get('finish_reason')
                else:
                    conn.close(); conn = None
                    if _is_fatal(resp.status, raw):
                        raise FatalAPIError(f'HTTP {resp.status}: {raw[:300]}')
                    if resp.status == 400 and _negotiate_400(caps, raw):
                        with _LOCK:
                            _CAPS[cap_key] = caps
                        continue
                    if resp.status in RETRYABLE_STATUS and attempt < max_retries:
                        ra = resp.getheader('Retry-After')
                        delay = float(ra) if ra and ra.replace('.', '', 1).isdigit() else min(30.0, 1.5 ** attempt + random.uniform(0.2, 1.2))
                        if resp.status == 429:
                            with _LOCK:
                                _COOLDOWN[cap_key] = max(_COOLDOWN.get(cap_key, 0.0), time.monotonic() + delay)
                        time.sleep(delay)
                        last_err = RuntimeError(f'HTTP {resp.status}: {raw[:200]}')
                        continue
                    raise RuntimeError(f'HTTP {resp.status}: {raw[:300]}')
            return {'decision': extract_decision(text), 'text': text, 'usage': usage, 'finish_reason': finish}
        except (FatalAPIError, InterruptedError):
            raise
        except Exception as exc:
            last_err = exc
            if conn is not None:
                try: conn.close()
                except Exception: pass
            if attempt >= max_retries:
                raise
            time.sleep(min(20.0, 1.6 ** attempt + random.uniform(0.2, 1.0)))
        finally:
            if acquired and concurrency_limiter is not None:
                concurrency_limiter.release()
    raise last_err or RuntimeError('API invocation failed')
