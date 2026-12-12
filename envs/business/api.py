"""Zero-dependency OpenAI-compatible Chat Completions client.

Optimized for throughput & token savings: compact JSON, keep-alive pool with stale-socket
eviction & instant reconnect, SSE streaming with idle/no-data/total deadlines, interruptible
backoff, shift-aligned rolling Anthropic prompt caching (<=3 breakpoints), automatic prefix
stability for non-Claude KV caches, HTTP 400 auto-negotiation, and shared 429 cooldown.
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
POOL_IDLE_TTL = 25.0
RETRYABLE_STATUS = frozenset({408, 409, 429, 500, 502, 503, 504, 520, 522, 524, 529})

_LOCK = threading.Lock()
_CAPS: dict[tuple[str, str], dict] = {}
_POOL: dict[tuple[str, str, int], list[tuple[object, float]]] = {}
_COOLDOWN: dict[tuple[str, str], float] = {}


class FatalAPIError(RuntimeError):
    """Non-retryable auth, credit, or invalid-model error."""


def reset_runtime_caches() -> None:
    with _LOCK:
        _CAPS.clear()
        _COOLDOWN.clear()


def _dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'))


def _sleep_interruptible(seconds: float, stop_event=None) -> None:
    end = time.monotonic() + max(0.0, seconds)
    while True:
        if stop_event is not None and stop_event.is_set():
            raise InterruptedError('Cancelled')
        rem = end - time.monotonic()
        if rem <= 0:
            return
        time.sleep(min(0.5, rem))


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


def _normalize_decision(obj: dict) -> dict:
    if 'actions' not in obj and isinstance(obj.get('action'), str):
        return {'actions': [obj]}
    if 'actions' in obj and isinstance(obj['actions'], dict):
        return {'actions': [obj['actions']]}
    return obj


def extract_decision(text: str) -> dict:
    raw = (text or '').strip()
    for cand in [raw] + re.findall(r'```(?:json)?\s*(\{.*?\})\s*```', raw, re.S):
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return _normalize_decision(obj)
        except json.JSONDecodeError:
            pass
    dec = json.JSONDecoder()
    for i, ch in enumerate(raw):
        if ch == '{':
            try:
                obj, _ = dec.raw_decode(raw, i)
                if isinstance(obj, dict):
                    return _normalize_decision(obj)
            except json.JSONDecodeError:
                pass
    raise ValueError(f'No JSON object in response: {raw[:160]!r}')


def _is_fatal(status: int, body: str) -> bool:
    if status in (401, 402, 403):
        return True
    low = body.lower()
    return status in (400, 404) and any(
        t in low for t in ('invalid_api_key', 'user not found', 'model_not_found', 'not a valid model', 'insufficient_quota', 'insufficient credits')
    )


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
    """Preserve strictly append-only prefix order for BOTH automatic KV prefix caching
    (OpenAI/DeepSeek/GLM/vLLM) and explicit Anthropic rolling breakpoints (<=3 user markers).
    """
    if isinstance(prompt, str):
        return prompt
    if not isinstance(prompt, dict):
        return _dumps(prompt)

    volatile_keys = ('new_events', 'shift', 'budget', 'cash', 'state', 'portfolio_context', 'hq_summary')
    static = {k: v for k, v in prompt.items() if k not in ('events', 'prev_shift_events') and k not in volatile_keys}
    older = prompt.get('events') or []
    prev_shift = prompt.get('prev_shift_events') or []
    live = {k: prompt[k] for k in volatile_keys if k in prompt}

    if not use_cache:
        # Strict prefix-stable order: static -> older history -> prev_shift -> volatile tail
        ordered = dict(static)
        if older or prev_shift:
            ordered['events'] = list(older) + list(prev_shift)
        ordered.update(live)
        return _dumps(ordered)

    # Shift-aligned rolling Anthropic cache (<=3 markers total including system):
    #   Marker 1 (on system): ROLE instructions
    #   Marker 2 (static + events <= r-2): byte-exact hit from shift r-1!
    #   Marker 3 (shift r-1 events): primes shift r+1's byte-exact hit!
    #   Uncached tail: volatile shift-r live state + new_events
    blocks: list[dict] = []
    if older:
        blocks.append({'type': 'text', 'text': _dumps(static)})
        blocks.append({'type': 'text', 'text': _dumps({'events': older}), 'cache_control': {'type': 'ephemeral'}})
    else:
        blocks.append({'type': 'text', 'text': _dumps(static), 'cache_control': {'type': 'ephemeral'}})
    if prev_shift:
        blocks.append({'type': 'text', 'text': _dumps({'prev_shift_events': prev_shift}), 'cache_control': {'type': 'ephemeral'}})
    if live:
        blocks.append({'type': 'text', 'text': _dumps(live)})
    return blocks


def _borrow_conn(scheme: str, host: str, port: int, timeout: float) -> tuple[object, bool]:
    now = time.monotonic()
    with _LOCK:
        bucket = _POOL.get((scheme, host, port))
        while bucket:
            c, ts = bucket.pop()
            if now - ts <= POOL_IDLE_TTL:
                c.timeout = timeout
                return c, True
            try: c.close()
            except Exception: pass
    conn = (http.client.HTTPSConnection(host, port, timeout=timeout, context=ssl.create_default_context())
            if scheme == 'https' else http.client.HTTPConnection(host, port, timeout=timeout))
    return conn, False


def _return_conn(scheme: str, host: str, port: int, conn) -> None:
    with _LOCK:
        bucket = _POOL.setdefault((scheme, host, port), [])
        if len(bucket) < 128:
            bucket.append((conn, time.monotonic()))
            return
    try: conn.close()
    except Exception: pass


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
    cap_key, is_claude = (url, model), any(k in model.lower() for k in ('claude', 'anthropic'))
    deadline = time.monotonic() + total_timeout

    last_err: Exception | None = None
    attempt = 0
    while attempt <= max_retries:
        if stop_event is not None and stop_event.is_set():
            raise InterruptedError('Cancelled')
        with _LOCK:
            wait_s = _COOLDOWN.get(cap_key, 0.0) - time.monotonic()
            caps = dict(_CAPS.get(cap_key, {}))
        if wait_s > 0:
            _sleep_interruptible(min(wait_s, 15.0), stop_event)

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

        conn, reused, acquired = None, False, False
        try:
            if concurrency_limiter is not None:
                concurrency_limiter.acquire()
                acquired = True
            conn, reused = _borrow_conn(scheme, host, port, min(idle_timeout, max(5.0, deadline - time.monotonic())))
            conn.request('POST', path, body=_dumps(payload).encode('utf-8'), headers=headers)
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
                    try: conn.close()
                    except Exception: pass
                    conn = None
                    if _is_fatal(resp.status, raw):
                        raise FatalAPIError(f'HTTP {resp.status}: {raw[:300]}')
                    if resp.status == 400 and _negotiate_400(caps, raw):
                        with _LOCK: _CAPS[cap_key] = caps
                        continue
                    if resp.status in RETRYABLE_STATUS and attempt < max_retries:
                        ra = resp.getheader('Retry-After')
                        delay = min(60.0, float(ra)) if ra and ra.replace('.', '', 1).isdigit() else min(30.0, 1.5 ** attempt + random.uniform(0.2, 1.2))
                        if resp.status == 429:
                            with _LOCK: _COOLDOWN[cap_key] = max(_COOLDOWN.get(cap_key, 0.0), time.monotonic() + delay)
                        _sleep_interruptible(delay, stop_event)
                        last_err = RuntimeError(f'HTTP {resp.status}: {raw[:200]}')
                        attempt += 1
                        continue
                    raise RuntimeError(f'HTTP {resp.status}: {raw[:300]}')
            if not text.strip() and finish == 'content_filter' and attempt < max_retries:
                last_err = RuntimeError('Transient safeguard empty response')
                attempt += 1
                _sleep_interruptible(1.0 + random.uniform(0.1, 0.6), stop_event)
                continue
            return {'decision': extract_decision(text), 'text': text, 'usage': usage, 'finish_reason': finish}
        except (FatalAPIError, InterruptedError):
            raise
        except (http.client.RemoteDisconnected, http.client.BadStatusLine, BrokenPipeError, ConnectionResetError) as exc:
            if conn is not None:
                try: conn.close()
                except Exception: pass
            if reused:
                # Stale keep-alive socket: reconnect immediately without consuming retry budget
                continue
            last_err = exc
            if attempt >= max_retries:
                raise
            attempt += 1
            _sleep_interruptible(min(20.0, 1.6 ** attempt + random.uniform(0.2, 1.0)), stop_event)
        except Exception as exc:
            last_err = exc
            if conn is not None:
                try: conn.close()
                except Exception: pass
            if attempt >= max_retries:
                raise
            attempt += 1
            _sleep_interruptible(min(20.0, 1.6 ** attempt + random.uniform(0.2, 1.0)), stop_event)
        finally:
            if acquired and concurrency_limiter is not None:
                concurrency_limiter.release()
    raise last_err or RuntimeError('API invocation failed')
