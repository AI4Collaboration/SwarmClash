"""Zero-dependency OpenAI-compatible Chat Completions client for business desks."""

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
RESPONSE_FORMATS = ('auto', 'json_schema', 'json_object', 'none')
EFFORT_LEVELS = ('minimal', 'low', 'medium', 'high', 'xhigh')
RETRIABLE_STATUSES = {408, 409, 429, 500, 502, 503, 504}
FATAL_STATUSES = {400, 401, 402, 403, 404, 405, 422}
FENCE_RE = re.compile(r'^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$', re.DOTALL | re.IGNORECASE)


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


def _read_with_deadline(response, deadline, timeout):
    chunks = []
    sock = getattr(getattr(getattr(response, 'fp', None), 'raw', None), '_sock', None)
    reader = getattr(response, 'read1', response.read)
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f'request exceeded wall-clock timeout of {timeout}s')
        if sock is not None:
            try:
                sock.settimeout(max(0.05, remaining))
            except (AttributeError, OSError):
                pass
        chunk = reader(8192)
        if not chunk:
            break
        chunks.append(chunk)
    return b''.join(chunks).decode('utf-8', errors='replace')


def _build_payload(model, role, schema, packet, *, effort, service_tier, response_format, temperature, max_tokens, caps):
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
            {'role': 'user', 'content': json.dumps(packet, ensure_ascii=False)},
        ],
    }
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
    timeout=150,
    service_tier=None,
    response_format='auto',
    temperature=None,
    max_tokens=None,
    max_retries=4,
    extra_headers=None,
    concurrency_limiter=None,
    stop_event=None,
    sleep_fn=time.sleep,
):
    if response_format not in RESPONSE_FORMATS:
        raise ValueError(f'Unknown response_format: {response_format!r}')
    endpoint = chat_completions_url(base_url)
    host = urllib.parse.urlsplit(endpoint).hostname or ''
    if not api_key and host == 'api.openai.com':
        raise FatalAPIError(f'{actor}: missing API key (set {DEFAULT_API_KEY_ENV} or pass --api-key)')

    headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'User-Agent': 'swarmclash-business/1.0',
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
        )
        body_bytes = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        request = urllib.request.Request(endpoint, data=body_bytes, headers=headers, method='POST')
        gate = concurrency_limiter if concurrency_limiter is not None else nullcontext()

        try:
            with gate:
                if stop_event is not None and stop_event.is_set():
                    raise InterruptedError('Request cancelled by stop signal')
                deadline = time.monotonic() + float(timeout)
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    raw_response = _read_with_deadline(response, deadline, timeout)
        except InterruptedError:
            raise
        except urllib.error.HTTPError as exc:
            err_body = ''
            try:
                err_body = exc.read().decode('utf-8', errors='replace')
            except (OSError, http.client.HTTPException):
                pass
            err_clean = _sanitize(err_body, api_key)
            err_lower = err_clean.lower()
            if exc.code in (400, 422) and negotiation_attempts < 5:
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
            if exc.code in RETRIABLE_STATUSES and transient_attempt < max_retries:
                retry_after = exc.headers.get('Retry-After') if exc.headers else None
                delay = _retry_delay(transient_attempt, retry_after, timeout)
                if exc.code == 429:
                    _record_cooldown(endpoint, model, delay)
                _sleep_or_stop(delay, sleep_fn, stop_event)
                transient_attempt += 1
                continue
            err_cls = FatalAPIError if exc.code in FATAL_STATUSES else RuntimeError
            raise err_cls(f'{actor}: HTTP {exc.code} {err_clean[-350:]}') from None
        except (urllib.error.URLError, TimeoutError, socket.timeout, ssl.SSLError, http.client.HTTPException, OSError) as exc:
            if transient_attempt < max_retries:
                _sleep_or_stop(_retry_delay(transient_attempt, None, timeout), sleep_fn, stop_event)
                transient_attempt += 1
                continue
            raise RuntimeError(f'{actor}: request failed: {_sanitize(exc, api_key)}') from None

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
                or any(tok in err_str.lower() for tok in ('rate limit', 'overloaded', 'temporarily unavailable'))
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
