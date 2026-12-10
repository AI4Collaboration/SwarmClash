"""Zero-dependency OpenAI-compatible Chat Completions client with SSE streaming, keep-alive pooling, and prompt-cache support."""

from contextlib import nullcontext
from datetime import datetime, timezone
import email.utils
import http.client
import json
import os
import random
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

DEFAULT_BASE_URL = 'https://api.openai.com/v1'
DEFAULT_API_KEY_ENV = 'OPENAI_API_KEY'
DEFAULT_IDLE_TIMEOUT = 45
RESPONSE_FORMATS = ('auto', 'json_schema', 'json_object', 'none')
EFFORT_LEVELS = ('minimal', 'low', 'medium', 'high', 'xhigh')
RETRIABLE_STATUSES = {408, 409, 429, 500, 502, 503, 504, 520, 522, 524, 529}
FATAL_STATUSES = {400, 401, 402, 403, 404, 405, 422}
FENCE_RE = re.compile(r'^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$', re.DOTALL | re.IGNORECASE)
_ORIG_URLOPEN = urllib.request.urlopen
_THREAD_LOCAL = threading.local()


class FatalAPIError(RuntimeError):
    """Non-retriable OpenAI-compatible API error (auth, missing model, policy refusal, invalid request)."""


_CAP_LOCK = threading.Lock()
_CAPABILITIES = {}
_COOLDOWN_LOCK = threading.Lock()
_COOLDOWN_UNTIL = {}


def clear_capability_cache():
    with _CAP_LOCK:
        _CAPABILITIES.clear()
    with _COOLDOWN_LOCK:
        _COOLDOWN_UNTIL.clear()


def _sleep_or_stop(seconds, sleep_fn, stop_event):
    if stop_event is not None and stop_event.is_set():
        raise InterruptedError('Request cancelled by stop signal')
    if stop_event is not None and sleep_fn is time.sleep:
        if seconds > 0 and stop_event.wait(seconds):
            raise InterruptedError('Request cancelled by stop signal')
        return
    sleep_fn(seconds)
    if stop_event is not None and stop_event.is_set():
        raise InterruptedError('Request cancelled by stop signal')


def _wait_for_cooldown(endpoint, model, sleep_fn, stop_event=None):
    key = (endpoint, model)
    with _COOLDOWN_LOCK:
        until = _COOLDOWN_UNTIL.get(key, 0.0)
    remaining = until - time.monotonic()
    if remaining > 0:
        _sleep_or_stop(remaining, sleep_fn, stop_event)


def _record_cooldown(endpoint, model, seconds):
    if seconds <= 0:
        return
    key = (endpoint, model)
    target = time.monotonic() + min(seconds, 60.0)
    with _COOLDOWN_LOCK:
        if target > _COOLDOWN_UNTIL.get(key, 0.0):
            _COOLDOWN_UNTIL[key] = target


def chat_completions_url(base_url=None):
    raw = (base_url or os.environ.get('OPENAI_BASE_URL') or DEFAULT_BASE_URL).strip()
    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        raise ValueError(f'Invalid OpenAI-compatible base URL: {raw!r}')
    normalized = raw.rstrip('/')
    if normalized.endswith('/chat/completions'):
        return normalized
    return normalized + '/chat/completions'


def parse_extra_headers(items):
    headers = {}
    for item in items or ():
        if '=' in item:
            key, value = item.split('=', 1)
        elif ':' in item:
            key, value = item.split(':', 1)
        else:
            raise ValueError(f'Header must be KEY=VALUE or KEY: VALUE, got {item!r}')
        key, value = key.strip(), value.strip()
        if not key or '\r' in key or '\n' in key or '\r' in value or '\n' in value:
            raise ValueError(f'Invalid HTTP header: {item!r}')
        headers[key] = value
    return headers


def _sanitize(text, secret):
    cleaned = str(text)
    if secret:
        cleaned = cleaned.replace(secret, '[REDACTED]')
    return cleaned


def extract_text(message):
    content = message.get('content')
    if isinstance(content, str):
        text = content.strip()
    elif isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and part.get('type') in (None, 'text', 'output_text'):
                piece = part.get('text')
                if isinstance(piece, str):
                    parts.append(piece)
        text = ''.join(parts).strip()
    else:
        text = ''
    if not text:
        refusal = message.get('refusal')
        if refusal:
            raise ValueError(f'provider_refusal: {str(refusal)[:300]}')
        raise ValueError('empty completion content')
    return text


THINK_END_RE = re.compile(r'</think\s*>', re.IGNORECASE)


def _parse_actions_json(candidate):
    try:
        data = json.loads(candidate)
    except ValueError:
        try:
            data = json.loads(candidate, strict=False)
        except ValueError:
            return None
        if isinstance(data, dict) and isinstance(data.get('actions'), list):
            return json.dumps(data, ensure_ascii=False, separators=(',', ':')), data
        return None
    if isinstance(data, dict) and isinstance(data.get('actions'), list):
        return candidate, data
    return None


def _extract_json_from_segment(segment):
    stripped = segment.strip()
    direct = _parse_actions_json(stripped)
    if direct is not None:
        return direct
    match = FENCE_RE.match(stripped)
    if match:
        inner = _parse_actions_json(match.group(1).strip())
        if inner is not None:
            return inner
    for strict in (True, False):
        decoder = json.JSONDecoder(strict=strict)
        found = None
        idx = stripped.find('{')
        while idx != -1:
            try:
                data, end = decoder.raw_decode(stripped, idx)
            except ValueError:
                pass
            else:
                if isinstance(data, dict) and isinstance(data.get('actions'), list):
                    raw = stripped[idx:end] if strict else json.dumps(data, ensure_ascii=False, separators=(',', ':'))
                    found = (raw, data)
            idx = stripped.find('{', idx + 1)
        if found is not None:
            return found
    return None


def extract_json_reply(text):
    matches = list(THINK_END_RE.finditer(text))
    if matches:
        after_think = _extract_json_from_segment(text[matches[-1].end():])
        if after_think is not None:
            return after_think
    result = _extract_json_from_segment(text)
    if result is not None:
        return result
    raise ValueError('incomplete transaction: response is not a JSON object with an actions list')


def _get_caps(endpoint, model):
    key = (endpoint, model)
    with _CAP_LOCK:
        return dict(_CAPABILITIES.get(key, {}))


def _update_caps(endpoint, model, **updates):
    key = (endpoint, model)
    with _CAP_LOCK:
        entry = _CAPABILITIES.setdefault(key, {})
        entry.update(updates)


def _is_fatal_model_or_auth_error(err_lower):
    return any(token in err_lower for token in (
        'model_not_found',
        'model not found',
        'does not exist',
        'invalid model',
        'invalid_api_key',
        'incorrect api key',
        'insufficient_quota',
        'insufficient_credits',
        'insufficient credits',
        'payment required',
        'credit balance',
        'context_length',
        'maximum context',
        'too many tokens',
        'token limit',
    ))


def _negotiate_400(endpoint, model, payload, effective_format, requested_format, err_lower):
    if _is_fatal_model_or_auth_error(err_lower):
        return False
    if 'stream_options' in payload and ('stream_options' in err_lower or 'include_usage' in err_lower):
        _update_caps(endpoint, model, no_stream_options=True)
        return True
    if payload.get('stream') and 'stream' in err_lower and 'stream_options' not in err_lower:
        _update_caps(endpoint, model, no_stream=True, no_stream_options=True)
        return True
    user_content = payload.get('messages', [{}])[-1].get('content')
    if isinstance(user_content, list) and any(tok in err_lower for tok in ('cache_control', 'content', 'string', 'array')):
        _update_caps(endpoint, model, no_cache_control=True)
        return True
    if 'reasoning_effort' in payload and (
        'reasoning_effort' in err_lower
        or ('reasoning' in err_lower and any(w in err_lower for w in (
            'unsupported', 'unrecognized', 'unknown', 'not supported', 'invalid', 'extra', 'not allowed',
        )))
    ):
        _update_caps(endpoint, model, no_reasoning_effort=True)
        return True
    if 'service_tier' in payload and 'service_tier' in err_lower:
        _update_caps(endpoint, model, no_service_tier=True)
        return True
    if 'temperature' in payload and 'temperature' in err_lower:
        _update_caps(endpoint, model, no_temperature=True)
        return True
    if 'max_tokens' in payload and 'max_completion_tokens' in err_lower:
        _update_caps(endpoint, model, use_max_completion_tokens=True)
        return True
    if requested_format == 'auto':
        if effective_format == 'json_schema' and any(
            token in err_lower for token in ('response_format', 'json_schema', 'structured', 'schema', 'strict', 'grammar')
        ):
            _update_caps(endpoint, model, response_format='json_object')
            return True
        if effective_format == 'json_object' and any(
            token in err_lower for token in ('response_format', 'json_object')
        ):
            _update_caps(endpoint, model, response_format='none')
            return True
    if any(tok in err_lower for tok in ('extra inputs are not permitted', 'unrecognized request argument')):
        if 'reasoning_effort' in payload:
            _update_caps(endpoint, model, no_reasoning_effort=True)
            return True
        if 'stream_options' in payload:
            _update_caps(endpoint, model, no_stream_options=True)
            return True
        if isinstance(user_content, list):
            _update_caps(endpoint, model, no_cache_control=True)
            return True
        if 'service_tier' in payload:
            _update_caps(endpoint, model, no_service_tier=True)
            return True
        if 'temperature' in payload:
            _update_caps(endpoint, model, no_temperature=True)
            return True
    return False


def _retry_delay(attempt, retry_after, timeout):
    if retry_after:
        try:
            seconds = float(retry_after)
            if seconds >= 0:
                return min(seconds, float(timeout), 60.0)
        except ValueError:
            try:
                dt = email.utils.parsedate_to_datetime(retry_after)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                seconds = (dt - datetime.now(timezone.utc)).total_seconds()
                if seconds >= 0:
                    return min(seconds, float(timeout), 60.0)
            except (TypeError, ValueError):
                pass
    return min(30.0, (2 ** attempt) + random.uniform(0.0, 0.5))


def _has_proxy_env():
    return any(os.environ.get(k) for k in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'))


def _get_pool_conn(parsed, connect_timeout):
    pool = getattr(_THREAD_LOCAL, 'conns', None)
    if pool is None:
        pool = {}
        _THREAD_LOCAL.conns = pool
    key = (parsed.scheme, parsed.hostname, parsed.port)
    conn = pool.get(key)
    if conn is not None and conn.sock is not None:
        return key, conn, True
    if conn is not None:
        try:
            conn.close()
        except OSError:
            pass
    if parsed.scheme == 'https':
        conn = http.client.HTTPSConnection(parsed.hostname, parsed.port, timeout=connect_timeout)
    else:
        conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=connect_timeout)
    pool[key] = conn
    return key, conn, False


def _drop_pool_conn(key):
    pool = getattr(_THREAD_LOCAL, 'conns', None)
    if not pool:
        return
    conn = pool.pop(key, None)
    if conn is not None:
        try:
            conn.close()
        except OSError:
            pass


def _extract_sock(response, conn=None):
    if conn is not None and getattr(conn, 'sock', None) is not None:
        return conn.sock
    fp = getattr(response, 'fp', None)
    raw = getattr(fp, 'raw', None)
    return getattr(raw, '_sock', None)


def _read_chunk_with_deadlines(reader, sock, deadline, last_byte_at, idle_limit, timeout, stop_event):
    while True:
        if stop_event is not None and stop_event.is_set():
            raise InterruptedError('Request cancelled by stop signal')
        now = time.monotonic()
        rem_total = deadline - now
        if rem_total <= 0:
            raise TimeoutError(f'request exceeded wall-clock timeout of {timeout}s')
        rem_idle = (last_byte_at + idle_limit) - now
        if rem_idle <= 0:
            raise TimeoutError(f'stream idle for {idle_limit:.0f}s with no data')
        step = min(rem_total, rem_idle, 1.0) if stop_event is not None else min(rem_total, rem_idle)
        if sock is not None:
            try:
                sock.settimeout(max(0.05, step))
            except (AttributeError, OSError):
                pass
        try:
            return reader(8192)
        except (TimeoutError, socket.timeout):
            if stop_event is not None and stop_event.is_set():
                raise InterruptedError('Request cancelled by stop signal')
            now2 = time.monotonic()
            if now2 >= deadline:
                raise TimeoutError(f'request exceeded wall-clock timeout of {timeout}s') from None
            if now2 >= last_byte_at + idle_limit:
                raise TimeoutError(f'stream idle for {idle_limit:.0f}s with no data') from None
            continue


def _parse_sse_stream(reader, sock, deadline, timeout, idle_timeout, stop_event):
    idle_limit = min(float(idle_timeout), float(timeout))
    data_limit = min(max(idle_limit, 40.0), float(timeout))
    now = time.monotonic()
    last_byte_at = now
    last_data_at = now

    buf = b''
    content_parts = []
    refusal_parts = []
    finish_reason = None
    resp_id = None
    resp_model = None
    usage = None
    stream_error = None
    done = False

    def handle_line(line):
        nonlocal finish_reason, resp_id, resp_model, usage, stream_error, done, last_data_at
        line = line.strip()
        if not line or line.startswith(':'):
            return
        if not line.startswith('data:'):
            return
        payload_str = line[5:].strip()
        last_data_at = time.monotonic()
        if payload_str == '[DONE]':
            done = True
            return
        try:
            event = json.loads(payload_str)
        except ValueError:
            return
        if not isinstance(event, dict):
            return
        if 'error' in event and not event.get('choices'):
            stream_error = event['error']
            return
        if isinstance(event.get('id'), str) and event['id']:
            resp_id = event['id']
        if isinstance(event.get('model'), str) and event['model']:
            resp_model = event['model']
        if isinstance(event.get('usage'), dict):
            usage = event['usage']
        choices = event.get('choices')
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            c0 = choices[0]
            if c0.get('finish_reason'):
                finish_reason = c0['finish_reason']
            delta = c0.get('delta') or c0.get('message')
            if isinstance(delta, dict):
                piece = delta.get('content')
                if isinstance(piece, str):
                    content_parts.append(piece)
                ref = delta.get('refusal')
                if isinstance(ref, str):
                    refusal_parts.append(ref)

    while not done:
        chunk = _read_chunk_with_deadlines(reader, sock, deadline, last_byte_at, idle_limit, timeout, stop_event)
        if not chunk:
            break
        last_byte_at = time.monotonic()
        buf += chunk
        while b'\n' in buf:
            raw_line, buf = buf.split(b'\n', 1)
            handle_line(raw_line.decode('utf-8', errors='replace'))
            if done or stream_error is not None:
                break
        if stream_error is not None:
            return {'error': stream_error}
        if not done and (time.monotonic() - last_data_at) > data_limit:
            raise TimeoutError(f'stream received no completion data for {data_limit:.0f}s')

    if buf.strip() and not done and stream_error is None:
        handle_line(buf.decode('utf-8', errors='replace'))
    if stream_error is not None:
        return {'error': stream_error}

    msg = {'role': 'assistant', 'content': ''.join(content_parts)}
    if refusal_parts:
        msg['refusal'] = ''.join(refusal_parts)
    result = {'choices': [{'finish_reason': finish_reason, 'message': msg}]}
    if resp_id:
        result['id'] = resp_id
    if resp_model:
        result['model'] = resp_model
    if usage is not None:
        result['usage'] = usage
    return result


def _read_with_deadline(response, deadline, timeout, idle_timeout=DEFAULT_IDLE_TIMEOUT, stop_event=None, conn=None):
    sock = _extract_sock(response, conn)
    reader = getattr(response, 'read1', response.read)
    content_type = ''
    if getattr(response, 'headers', None) is not None:
        content_type = (response.headers.get('Content-Type') or '').lower()
    if 'text/event-stream' in content_type:
        return _parse_sse_stream(reader, sock, deadline, timeout, idle_timeout, stop_event)
    idle_limit = min(float(idle_timeout), float(timeout))
    chunks = []
    last_byte_at = time.monotonic()
    while True:
        chunk = _read_chunk_with_deadlines(reader, sock, deadline, last_byte_at, idle_limit, timeout, stop_event)
        if not chunk:
            break
        last_byte_at = time.monotonic()
        chunks.append(chunk)
    return b''.join(chunks).decode('utf-8', errors='replace')


def _format_user_content(model, packet, caps):
    raw_json = json.dumps(packet, ensure_ascii=False, separators=(',', ':'))
    model_low = (model or '').lower()
    if ('claude' in model_low or 'anthropic' in model_low) and not caps.get('no_cache_control'):
        receipts = packet.get('receipts') if isinstance(packet, dict) else None
        r_marker = ',"receipts":['
        s_marker = ',"shift":'
        r_idx = raw_json.find(r_marker)
        s_idx = raw_json.find(s_marker)
        # Element-for-element shift-aligned multi-breakpoint Anthropic KV caching:
        #   Block 0: 100% immutable static prefix ([:r_idx + len(r_marker)])
        #   Blocks 1..m: one immutable text block per historical shift's receipts (grouped by item['round']),
        #     so Shift r+1's array [Block 0, s0, s1, ..., s_{r-1}] is 100% element-for-element & byte-for-byte
        #     identical to Shift r's cached prefix! Uses at most 3 cache_control breakpoints (<= Anthropic limit of 4).
        if r_idx >= 1024 and s_idx > r_idx and isinstance(receipts, list) and receipts:
            rec_start = r_idx + len(r_marker)
            rec_end = s_idx - 1 if raw_json[s_idx - 1:s_idx] == ']' else s_idx
            groups = []
            cur_rnd = None
            cur_items = []
            for item in receipts:
                rnd = item.get('round', 0) if isinstance(item, dict) else 0
                if cur_rnd is not None and rnd != cur_rnd:
                    groups.append(cur_items)
                    cur_items = []
                cur_rnd = rnd
                cur_items.append(item)
            if cur_items:
                groups.append(cur_items)

            shift_texts = []
            for gi, grp in enumerate(groups):
                chunk = ','.join(json.dumps(it, ensure_ascii=False, separators=(',', ':')) for it in grp)
                if gi > 0:
                    chunk = ',' + chunk
                shift_texts.append(chunk)

            # Verify exact byte equality with raw_json before emitting split blocks.
            if ''.join(shift_texts) == raw_json[rec_start:rec_end]:
                blocks = [{'type': 'text', 'text': raw_json[:rec_start], 'cache_control': {'type': 'ephemeral'}}]
                for chunk in shift_texts:
                    blocks.append({'type': 'text', 'text': chunk})
                # Place rolling cache breakpoints on the penultimate and latest shift blocks (max 3 total).
                if len(blocks) >= 3:
                    blocks[-2]['cache_control'] = {'type': 'ephemeral'}
                if len(blocks) >= 2:
                    blocks[-1]['cache_control'] = {'type': 'ephemeral'}
                blocks.append({'type': 'text', 'text': raw_json[rec_end:]})
                return blocks

        if r_idx >= 1024 and s_idx > r_idx:
            return [
                {'type': 'text', 'text': raw_json[:r_idx], 'cache_control': {'type': 'ephemeral'}},
                {'type': 'text', 'text': raw_json[r_idx:]},
            ]
        if s_idx >= 1024:
            return [
                {'type': 'text', 'text': raw_json[:s_idx], 'cache_control': {'type': 'ephemeral'}},
                {'type': 'text', 'text': raw_json[s_idx:]},
            ]
    return raw_json


def _build_payload(model, role, schema, packet, *, effort, service_tier, response_format, temperature, max_tokens, caps, stream=True):
    if response_format == 'auto':
        effective_format = caps.get('response_format', 'json_schema')
    else:
        effective_format = response_format

    if effective_format == 'json_schema':
        system_prompt = role
    elif effective_format == 'json_object':
        system_prompt = (
            role
            + '\nReturn only a JSON object matching this JSON Schema '
            + '(use [] for empty to/refs arrays and "" for empty note, never null):\n'
            + json.dumps(schema, separators=(',', ':'))
        )
    else:
        system_prompt = (
            role
            + '\nReturn only a raw JSON object with no markdown fences or extra text, '
            + 'matching this JSON Schema (use [] for empty to/refs arrays and "" for empty note, never null):\n'
            + json.dumps(schema, separators=(',', ':'))
        )

    payload = {
        'model': model,
        'messages': [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': _format_user_content(model, packet, caps)},
        ],
    }
    if stream and not caps.get('no_stream'):
        payload['stream'] = True
        if not caps.get('no_stream_options'):
            payload['stream_options'] = {'include_usage': True}
    if effective_format == 'json_schema':
        payload['response_format'] = {
            'type': 'json_schema',
            'json_schema': {
                'name': 'business_desk_actions',
                'strict': True,
                'schema': schema,
            },
        }
    elif effective_format == 'json_object':
        payload['response_format'] = {'type': 'json_object'}

    if effort in EFFORT_LEVELS and not caps.get('no_reasoning_effort'):
        payload['reasoning_effort'] = effort
    if service_tier is not None and not caps.get('no_service_tier'):
        payload['service_tier'] = service_tier
    if temperature is not None and not caps.get('no_temperature'):
        payload['temperature'] = temperature
    if max_tokens is not None:
        key = 'max_completion_tokens' if caps.get('use_max_completion_tokens') else 'max_tokens'
        payload[key] = max_tokens
    return payload, effective_format


def _send_http_request(endpoint, body_bytes, headers, timeout, idle_timeout, stop_event):
    deadline = time.monotonic() + float(timeout)
    use_pool = (urllib.request.urlopen is _ORIG_URLOPEN) and not _has_proxy_env()
    if not use_pool:
        request = urllib.request.Request(endpoint, data=body_bytes, headers=headers, method='POST')
        with urllib.request.urlopen(request, timeout=timeout) as response:
            parsed_or_raw = _read_with_deadline(response, deadline, timeout, idle_timeout, stop_event)
            return response.status, response.headers, parsed_or_raw

    parsed = urllib.parse.urlsplit(endpoint)
    path = parsed.path or '/'
    if parsed.query:
        path = f'{path}?{parsed.query}'
    req_headers = dict(headers)
    req_headers.setdefault('Connection', 'keep-alive')

    for pool_try in range(2):
        connect_timeout = min(float(idle_timeout), max(1.0, deadline - time.monotonic()))
        key, conn, reused = _get_pool_conn(parsed, connect_timeout)
        try:
            conn.request('POST', path, body=body_bytes, headers=req_headers)
            if conn.sock is not None:
                try:
                    conn.sock.settimeout(min(float(idle_timeout), max(0.05, deadline - time.monotonic())))
                except (AttributeError, OSError):
                    pass
            response = conn.getresponse()
            status = response.status
            resp_headers = response.headers
            if status >= 400:
                err_raw = _read_with_deadline(response, deadline, timeout, idle_timeout, stop_event, conn=conn)
                if isinstance(err_raw, dict):
                    err_raw = json.dumps(err_raw, ensure_ascii=False)
                if response.will_close:
                    _drop_pool_conn(key)
                return status, resp_headers, err_raw
            body = _read_with_deadline(response, deadline, timeout, idle_timeout, stop_event, conn=conn)
            if response.will_close:
                _drop_pool_conn(key)
            return status, resp_headers, body
        except (http.client.RemoteDisconnected, http.client.BadStatusLine, BrokenPipeError, ConnectionResetError) as exc:
            _drop_pool_conn(key)
            if reused and pool_try == 0:
                continue
            raise exc
        except BaseException:
            _drop_pool_conn(key)
            raise


def invoke_chat_completion(
    actor,
    packet,
    role,
    schema,
    *,
    model,
    digest_fn,
    api_key=None,
    base_url=None,
    effort=None,
    timeout=180,
    idle_timeout=DEFAULT_IDLE_TIMEOUT,
    service_tier=None,
    response_format='auto',
    temperature=None,
    max_tokens=None,
    max_retries=4,
    extra_headers=None,
    concurrency_limiter=None,
    stop_event=None,
    sleep_fn=time.sleep,
    stream=True,
):
    endpoint = chat_completions_url(base_url)
    headers = {
        'Content-Type': 'application/json',
        'Accept': 'text/event-stream, application/json',
        'User-Agent': 'SwarmClash/1.0',
    }
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'
    if extra_headers:
        headers.update(extra_headers)

    negotiation_attempts = 0
    transient_attempt = 0
    format_attempt = 0
    effective_max_tokens = max_tokens
    max_format_retries = min(3, max_retries)

    while True:
        if stop_event is not None and stop_event.is_set():
            raise InterruptedError('Request cancelled by stop signal')
        _wait_for_cooldown(endpoint, model, sleep_fn, stop_event)
        caps = _get_caps(endpoint, model)
        payload, effective_format = _build_payload(
            model,
            role,
            schema,
            packet,
            effort=effort,
            service_tier=service_tier,
            response_format=response_format,
            temperature=temperature,
            max_tokens=effective_max_tokens,
            caps=caps,
            stream=stream,
        )
        body_bytes = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        gate = concurrency_limiter if concurrency_limiter is not None else nullcontext()

        http_status = 200
        http_headers = None
        raw_response = None
        try:
            with gate:
                if stop_event is not None and stop_event.is_set():
                    raise InterruptedError('Request cancelled by stop signal')
                http_status, http_headers, raw_response = _send_http_request(
                    endpoint, body_bytes, headers, timeout, idle_timeout, stop_event
                )
        except InterruptedError:
            raise
        except urllib.error.HTTPError as exc:
            http_status = exc.code
            http_headers = exc.headers
            try:
                raw_response = exc.read().decode('utf-8', errors='replace')
            except (OSError, http.client.HTTPException):
                raw_response = ''
        except (urllib.error.URLError, TimeoutError, socket.timeout, ssl.SSLError, http.client.HTTPException, OSError) as exc:
            if transient_attempt < max_retries:
                # Stalled sockets already waited out idle_timeout; retry quickly on first timeout instead of extra sleep.
                delay = (
                    random.uniform(0.1, 0.35)
                    if transient_attempt == 0 and isinstance(exc, (TimeoutError, socket.timeout))
                    else _retry_delay(transient_attempt, None, timeout)
                )
                _sleep_or_stop(delay, sleep_fn, stop_event)
                transient_attempt += 1
                continue
            raise RuntimeError(f'{actor}: request failed: {_sanitize(exc, api_key)}') from None

        if http_status >= 400:
            err_clean = _sanitize(raw_response or '', api_key)
            err_lower = err_clean.lower()
            if http_status in (400, 422) and negotiation_attempts < 6:
                if (
                    effective_max_tokens != max_tokens
                    and any(tok in err_lower for tok in ('max_tokens', 'max_completion_tokens'))
                ):
                    effective_max_tokens = max_tokens
                    negotiation_attempts += 1
                    continue
                if _negotiate_400(endpoint, model, payload, effective_format, response_format, err_lower):
                    negotiation_attempts += 1
                    continue
            if http_status in RETRIABLE_STATUSES and transient_attempt < max_retries:
                retry_after = http_headers.get('Retry-After') if http_headers else None
                delay = _retry_delay(transient_attempt, retry_after, timeout)
                if http_status == 429:
                    _record_cooldown(endpoint, model, delay)
                _sleep_or_stop(delay, sleep_fn, stop_event)
                transient_attempt += 1
                continue
            err_cls = FatalAPIError if http_status in FATAL_STATUSES else RuntimeError
            raise err_cls(f'{actor}: HTTP {http_status} {err_clean[-350:]}') from None

        if isinstance(raw_response, dict):
            data = raw_response
        else:
            try:
                data = json.loads(raw_response)
            except ValueError:
                if transient_attempt < max_retries:
                    _sleep_or_stop(_retry_delay(transient_attempt, None, timeout), sleep_fn, stop_event)
                    transient_attempt += 1
                    continue
                raise RuntimeError(f'{actor}: non-JSON HTTP response {_sanitize(raw_response, api_key)[-350:]}') from None

        if isinstance(data, dict) and 'error' in data and not data.get('choices'):
            err_obj = data['error']
            err_str = _sanitize(json.dumps(err_obj, ensure_ascii=False), api_key)
            code = err_obj.get('code') if isinstance(err_obj, dict) else None
            retriable = (
                code in RETRIABLE_STATUSES
                or str(code) in {str(c) for c in RETRIABLE_STATUSES}
                or any(tok in err_str.lower() for tok in ('rate limit', 'overloaded', 'temporarily unavailable', 'timeout', 'disconnected'))
            )
            if retriable and transient_attempt < max_retries:
                _sleep_or_stop(_retry_delay(transient_attempt, None, timeout), sleep_fn, stop_event)
                transient_attempt += 1
                continue
            err_cls = RuntimeError if retriable else FatalAPIError
            raise err_cls(f'{actor}: provider error {err_str[-350:]}')

        choices = data.get('choices') if isinstance(data, dict) else None
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            if transient_attempt < max_retries:
                _sleep_or_stop(_retry_delay(transient_attempt, None, timeout), sleep_fn, stop_event)
                transient_attempt += 1
                continue
            raise RuntimeError(f'{actor}: missing choices in completion response')

        choice = choices[0]
        message = choice.get('message')
        if not isinstance(message, dict):
            if transient_attempt < max_retries:
                _sleep_or_stop(_retry_delay(transient_attempt, None, timeout), sleep_fn, stop_event)
                transient_attempt += 1
                continue
            raise RuntimeError(f'{actor}: missing message in completion response')

        finish = choice.get('finish_reason')
        try:
            text = extract_text(message)
            raw_answer, _ = extract_json_reply(text)
        except ValueError as exc:
            msg = str(exc)
            if msg.startswith('provider_refusal:'):
                # Retry transient automated safeguard false-positives (e.g. cyber-classifier blips) up to 2 times.
                if ('cyber' in msg.lower() or 'flagged' in msg.lower()) and format_attempt < min(2, max_format_retries):
                    _sleep_or_stop(min(3.0, 1.0 * (format_attempt + 1)), sleep_fn, stop_event)
                    format_attempt += 1
                    continue
                raise FatalAPIError(f'{actor}: {msg}') from None
            if format_attempt < max_format_retries:
                if finish == 'length':
                    effective_max_tokens = min(32768, max(8192, (effective_max_tokens or 4096) * 2))
                _sleep_or_stop(min(2.0, 0.5 * (format_attempt + 1)), sleep_fn, stop_event)
                format_attempt += 1
                continue
            if finish == 'length':
                suffix = ' (finish_reason=length; reasoning or output may have hit max_tokens)'
            elif finish:
                suffix = f' (finish_reason={finish})'
            else:
                suffix = ''
            raise RuntimeError(f'{actor}: {msg}{suffix}') from None

        resp_id = data.get('id')
        unique = uuid.uuid4().hex
        thread = f'{resp_id.strip()}:{unique[:12]}' if isinstance(resp_id, str) and resp_id.strip() else f'openai:{unique}'
        usage = data.get('usage') if isinstance(data.get('usage'), dict) else {}
        record = dict(
            actor=actor,
            model=model,
            packet=digest_fn(packet),
            answer=raw_answer,
            native=digest_fn(raw_answer),
            usage=usage,
            thread=thread,
        )
        if isinstance(finish, str) and finish:
            record['finish_reason'] = finish
        resp_model = data.get('model')
        if isinstance(resp_model, str) and resp_model.strip():
            record['response_model'] = resp_model.strip()
        return record
