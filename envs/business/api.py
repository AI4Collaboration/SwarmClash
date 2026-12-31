"""OpenAI-compatible Chat Completions with bounded retries and pooled HTTP connections."""
from __future__ import annotations

import hashlib
import http.client
import json
import math
import os
import random
import re
import select
import socket
import ssl
import threading
import time
import urllib.parse
import uuid
from collections import Counter
from contextlib import suppress
from email.utils import parsedate_to_datetime
from functools import lru_cache
from itertools import groupby
from pathlib import Path

DEFAULT_BASE_URL = 'https://api.openai.com/v1'
DEFAULT_IDLE_TIMEOUT = 180
DEFAULT_TOTAL_TIMEOUT = 900
DEFAULT_MAX_RETRIES = 4
NATIVE_INITIAL_TOKENS = 16_384
NATIVE_MAX_TOKENS = 64_000
MAX_DECISION_ACTIONS = 12
PROMPT_LAYOUT = 'desk-v2'
EFFORTS = ('default', 'none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max')
_ANTHROPIC_EFFORT = {
    'minimal': 'low', 'low': 'low', 'medium': 'medium',
    'high': 'high', 'xhigh': 'xhigh', 'max': 'max',
}
POOL_IDLE_TTL = 55.0
RETRYABLE_STATUS = frozenset({
    408, 409, 425, 429,
    500, 502, 503, 504,
    520, 521, 522, 523, 524, 525, 526, 529, 530,
})
CONTENT_FILTER_REASONS = frozenset({
    'content_filter', 'safety', 'prohibited_content', 'recitation', 'blocked', 'refusal',
})
CONTENT_FILTER_TOKENS = (
    'content_filter', 'content filter', 'content_management_policy', 'moderation',
    'safeguard', 'safety', 'flagged', 'prohibited_content', 'responsible_ai',
    'policy violation', 'output blocked', 'blocked by', 'inappropriate content',
)
_POLICY_REFUSAL = re.compile(r'"error_type"\s*:\s*"refusal"|\b(?:bio|cyber)_policy\b', re.IGNORECASE)
FATAL_TOKENS = (
    'invalid_api_key', 'incorrect api key', 'user not found', 'authentication',
    'model_not_found', 'not a valid model', 'does not exist',
    'insufficient_quota', 'insufficient credits', 'credit balance', 'billing',
)

_LOCK = threading.Lock()
_TLS = threading.local()
_CAPS: dict[tuple[str, str], dict] = {}
_POOL: dict[tuple[str, str, int], list[tuple[object, float]]] = {}
_COOLDOWN: dict[tuple[str, str], float] = {}
_PACE_UNTIL: dict[tuple[str, str], tuple[float, float]] = {}
_INFLIGHT_PREFIX: dict[tuple, threading.Event] = {}
_WARMED_PREFIXES: dict[tuple, float] = {}


class FatalAPIError(RuntimeError):
    """Non-retryable authentication, quota/credits, or invalid-model error."""


class InvalidResponse(ValueError):
    """No usable decision. Do not restart the entire trial after local retries."""


class ContextLimitError(InvalidResponse):
    """The observation cannot fit this model. Other trials may still run."""


class OutputLimitError(InvalidResponse):
    """Do not execute even syntactically complete JSON when generation was cut short."""


class RequestLimitExceeded(ValueError):
    """A caller-defined HTTP request limit has been reached."""


# Per-1M token USD rates: (uncached_input, cache_read, cache_write, output).
# Override or add custom models via SWARMCLASH_PRICING_JSON='{"my-model":[in,read,write,out]}'.
MODEL_PRICING_PER_1M: tuple[tuple[str, tuple[float, float, float, float]], ...] = (
    ('gpt-6.2-sol', (2.0, 0.1, 2.5, 10.0)),
    ('gpt-6.1-sol', (2.0, 0.1, 2.5, 10.0)),
    ('gpt-sol', (2.0, 0.1, 2.5, 10.0)),
    ('gpt-6-sol', (2.0, 0.2, 2.5, 10.0)),
    ('gpt-6.1-terra', (1.0, 0.05, 1.25, 5.0)),
    ('gpt-terra', (1.0, 0.05, 1.25, 5.0)),
    ('gpt-5.6-sol', (5.5, 0.55, 6.88, 33.0)),
    ('gpt-5.6-terra', (2.0, 0.2, 2.5, 12.0)),
    ('claude-opus-5-6', (4.0, 0.2, 5.0, 20.0)),
    ('claude-opus-5.6', (4.0, 0.2, 5.0, 20.0)),
    ('claude-opus-5-5', (4.0, 0.2, 5.0, 20.0)),
    ('claude-opus-5.5', (4.0, 0.2, 5.0, 20.0)),
    ('claude-opus-latest', (4.0, 0.2, 5.0, 20.0)),
    ('claude-opus-5', (5.0, 0.5, 6.25, 25.0)),
    ('claude-opus-4-1', (15.0, 1.5, 18.75, 75.0)),
    ('claude-opus-4.1', (15.0, 1.5, 18.75, 75.0)),
    ('claude-opus-4', (5.0, 0.5, 6.25, 25.0)),
    ('claude-sonnet-5-6', (2.0, 0.1, 2.5, 10.0)),
    ('claude-sonnet-5.6', (2.0, 0.1, 2.5, 10.0)),
    ('claude-sonnet-5-5', (2.0, 0.1, 2.5, 10.0)),
    ('claude-sonnet-5.5', (2.0, 0.1, 2.5, 10.0)),
    ('claude-sonnet-latest', (2.0, 0.1, 2.5, 10.0)),
    ('claude-sonnet-5', (2.0, 0.2, 2.5, 10.0)),
    ('claude-sonnet-4', (3.0, 0.3, 3.75, 15.0)),
    ('deepseek-v4.1-flash-1214', (0.15, 0.003, 0.15, 0.60)),
    ('deepseek-v4.1-flash-1017', (0.04, 0.01, 0.04, 0.30)),
    ('deepseek-v4.1-flash', (0.05, 0.02, 0.05, 0.24)),
    ('deepseek-v4-pro-0813', (1.32, 0.044, 1.32, 3.96)),
    ('deepseek-v4-pro', (0.89, 0.20, 0.89, 1.51)),
    ('deepseek-v4-flash', (0.06, 0.01, 0.06, 0.18)),
    ('deepseek-v3.2', (0.26, 0.13, 0.26, 0.38)),
    ('deepseek-r1', (0.50, 0.35, 0.50, 2.15)),
    ('nemotron-3-ultra-550b', (0.30, 0.06, 0.30, 1.20)),
    ('nemotron-3-super-120b', (0.075, 0.0, 0.075, 0.40)),
    ('nemotron-3.5-super', (0.15, 0.02, 0.15, 0.47)),
    ('nemotron-3.5-lightning', (0.05, 0.01, 0.05, 0.16)),
    ('glm-5.3-flash', (0.075, 0.015, 0.075, 0.25)),
    ('glm-5.3', (0.077, 0.076, 0.077, 1.554)),
)


def valid_token_count(value):
    return value is None or (type(value) is int and value >= 0)


def valid_cost(value):
    return value is None or (type(value) in (int, float) and 0 <= value < math.inf)


def valid_usage(usage):
    """Validate the fields we count; missing provider metrics are allowed."""
    if not isinstance(usage, dict):
        return False
    for key in ('prompt_tokens_details', 'completion_tokens_details', 'cost_details'):
        if usage.get(key) is not None and not isinstance(usage[key], dict):
            return False
    for source, keys in (
        (usage, ('prompt_tokens', 'completion_tokens', 'reasoning_tokens', 'cached_tokens',
                 'cache_read_input_tokens', 'cache_creation_input_tokens')),
        (usage.get('prompt_tokens_details') or {}, ('cached_tokens', 'write_cached_tokens', 'cache_write_tokens')),
        (usage.get('completion_tokens_details') or {}, ('reasoning_tokens',)),
    ):
        if not all(valid_token_count(source.get(key)) for key in keys):
            return False
    return valid_cost(usage.get('cost')) and valid_cost((usage.get('cost_details') or {}).get('upstream_inference_cost'))


def usage_tokens(usage):
    """Use the same provider fields in the invocation log and on offline replay."""
    details = usage.get('completion_tokens_details') or {}
    return (int(usage.get('prompt_tokens') or 0), int(usage.get('completion_tokens') or 0),
            int(details.get('reasoning_tokens') or usage.get('reasoning_tokens') or 0))


def usage_cache_tokens(usage) -> tuple[int, int]:
    """Return (cached_read_tokens, cache_write_tokens) from OpenAI or Anthropic usage dicts."""
    if not isinstance(usage, dict):
        return 0, 0
    details = usage.get('prompt_tokens_details') or {}
    read_tok = int(details.get('cached_tokens') or usage.get('cached_tokens')
                   or usage.get('cache_read_input_tokens') or 0)
    write_tok = int(details.get('write_cached_tokens') or details.get('cache_write_tokens')
                    or usage.get('cache_creation_input_tokens') or 0)
    return read_tok, write_tok


def usage_cost(usage) -> float | None:
    """Return USD cost, falling back to BYOK upstream_inference_cost when OpenRouter reports cost=0."""
    if not isinstance(usage, dict):
        return None
    raw = usage.get('cost')
    if usage.get('is_byok') and not raw:
        upstream = (usage.get('cost_details') or {}).get('upstream_inference_cost')
        if isinstance(upstream, (int, float)) and not isinstance(upstream, bool):
            return float(upstream)
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    return None


def model_pricing(model: str | None) -> tuple[float, float, float, float] | None:
    """Resolve (input, cache_read, cache_write, output) USD/1M token rates for known models."""
    if not model or not isinstance(model, str):
        return None
    low = model.strip().lower().removeprefix('~')
    if low.endswith(':free'):
        return (0.0, 0.0, 0.0, 0.0)
    is_batch = low.endswith(':batch')
    if ':' in low:
        low = low.split(':', 1)[0]
    slug = low.split('/')[-1]
    custom_raw = os.environ.get('SWARMCLASH_PRICING_JSON', '').strip()
    if custom_raw:
        custom = json.loads(custom_raw)
        if not isinstance(custom, dict):
            raise ValueError('SWARMCLASH_PRICING_JSON must map model names to four rates')
        for name in (model, low, slug):
            if name in custom:
                hit = custom[name]
                if (not isinstance(hit, list) or len(hit) != 4
                        or not all(type(x) in (int, float) and math.isfinite(x) and x >= 0 for x in hit)):
                    raise ValueError(f'Expected four nonnegative finite token prices for {name}')
                return tuple(r * 0.5 for r in hit) if is_batch and name != model else tuple(hit)
    for key, rates in MODEL_PRICING_PER_1M:
        if slug == key or slug.startswith(key):
            return tuple(r * 0.5 for r in rates) if is_batch else rates
    return None


def estimate_usage_cost(model: str | None, usage, *, pricing=None) -> float | None:
    """Prefer positive provider-reported cost; otherwise compute token-rate USD with cache discounts."""
    if not isinstance(usage, dict):
        return None
    reported = usage_cost(usage)
    is_free = isinstance(model, str) and model.strip().lower().endswith(':free')
    if reported is not None and (reported > 0 or is_free):
        return reported
    rates = model_pricing(model) if pricing is None else pricing[model]
    if rates is not None and usage.get('prompt_tokens') is not None and usage.get('completion_tokens') is not None:
        prompt, completion, _ = usage_tokens(usage)
        read_tok, write_tok = usage_cache_tokens(usage)
        uncached_in = max(0, prompt - read_tok - write_tok)
        in_r, read_r, write_r, out_r = rates
        return (uncached_in * in_r + read_tok * read_r + write_tok * write_r + completion * out_r) / 1_000_000.0
    return reported


class RequestBudget:
    """One per invocation, shared by all trials, workers and retries."""

    def __init__(self, limit: int):
        if type(limit) is not int or limit < 0:
            raise ValueError('Request limit must be a nonnegative integer')
        self.limit = limit
        self.used = 0
        self.reported = self.prompt = self.cached = self.cache_write = self.completion = self.reasoning = 0
        self.est_cost = 0.0
        self.est_priced = 0
        self.rejections = Counter()
        self.truncation_recoveries = 0
        self.reduced_decisions = 0
        self._lock = threading.Lock()

    def check(self):
        if self.used >= self.limit:
            raise RequestLimitExceeded(f'--max-requests {self.limit} reached; rerun to resume')

    def reserve(self):
        with self._lock:
            self.check()
            self.used += 1

    def observe(self, usage, model: str | None = None, *, pricing=None):
        # Count a provider response even if parsing fails, a hedge loses,
        # or the decision never reaches a committed shift.
        if not isinstance(usage, dict):
            return
        prompt, completion, reasoning = usage_tokens(usage)
        read_tok, write_tok = usage_cache_tokens(usage)
        est = estimate_usage_cost(model, usage, pricing=pricing)
        with self._lock:
            self.reported += int(usage.get('prompt_tokens') is not None and usage.get('completion_tokens') is not None)
            self.prompt += prompt
            self.cached += read_tok
            self.cache_write += write_tok
            self.completion += completion
            self.reasoning += reasoning
            if est is not None:
                self.est_cost += est
                self.est_priced += 1

    def summary(self):
        with self._lock:
            return dict(
                attempts=self.used, missing_usage=self.used - self.reported,
                prompt=self.prompt, cached=self.cached, cache_write=self.cache_write,
                completion=self.completion, reasoning=self.reasoning,
                estimated_cost_usd=(round(self.est_cost, 12) if self.est_priced else None),
                unpriced_attempts=self.used - self.est_priced,
                rejected_attempts=dict(self.rejections),
                truncated=sum(self.rejections[k] for k in TRUNCATED_FINISHES),
                truncation_recoveries=self.truncation_recoveries,
                reduced_decisions=self.reduced_decisions,
            )

    def reject(self, reason):
        with self._lock:
            self.rejections[reason] += 1

    def recovered(self, *, truncated, reduced):
        with self._lock:
            self.truncation_recoveries += int(truncated)
            self.reduced_decisions += int(reduced)


class AdaptiveLimiter:
    """Share a bounded request window. Back off once per congested cohort."""

    def __init__(self, maximum):
        self.maximum = maximum
        self.window = min(maximum, max(8, min(64, maximum // 4)))
        self.active = self.successes = 0
        self.last_cut = -1
        self.condition = threading.Condition()

    def acquire(self, timeout):
        with self.condition:
            if not self.condition.wait_for(lambda: self.active < self.window, timeout):
                return False
            self.active += 1
            return True

    def release(self):
        with self.condition:
            self.active -= 1
            self.condition.notify()

    def feedback(self, sent, congested):
        with self.condition:
            if sent <= self.last_cut:
                return
            if congested:
                floor = min(4, self.maximum)
                self.window = max(floor, self.window // 2)
                self.last_cut = time.monotonic()
                self.successes = 0
            elif self.last_cut < 0 and self.window < self.maximum:
                self.window = min(self.maximum, self.window + 4)
                self.condition.notify_all()
            else:
                self.successes += 1
                if self.successes >= max(2, self.window // 3) and self.window < self.maximum:
                    self.window += 1
                    self.successes = 0
                    self.condition.notify()


class RequestCancellation:
    """Cancel a worker's blocked read without closing a socket already returned to the pool."""

    __slots__ = ('_cancelled', '_lock', '_parent', '_socket', 'first_delta', 'last_progress', 'prefill_event', 'started_at')

    def __init__(self, parent=None):
        self._parent = parent
        self._cancelled = False
        self._lock = threading.Lock()
        self._socket = None
        self.started_at = self.first_delta = self.last_progress = self.prefill_event = None

    def progress(self, now):
        if self.first_delta is None:
            self.first_delta = now
            if self.prefill_event is not None:
                self.prefill_event.set()
        self.last_progress = now

    def is_set(self):
        return self._cancelled or (self._parent is not None and self._parent.is_set())

    def set(self):
        with self._lock:
            self._cancelled = True
            if self._socket is not None:
                with suppress(OSError):
                    self._socket.shutdown(socket.SHUT_RDWR)

    def attach(self, sock):
        with self._lock:
            if sock is not None and self.is_set():
                raise InterruptedError('Cancelled')
            self._socket = sock


class _ProviderError(RuntimeError):
    def __init__(self, status, body, retry_after=None):
        self.status = status
        self.body = body
        self.retry_after = retry_after
        super().__init__(f'HTTP {status}: {body[:300]}')


# Whole-trial retries are limited to recoverable transport failures.
TRANSPORT_ERRORS = (ConnectionError, TimeoutError, socket.gaierror, socket.herror, ssl.SSLError,
                    http.client.HTTPException, _ProviderError)


def reset_runtime_caches() -> None:
    with _LOCK:
        _CAPS.clear()
        _COOLDOWN.clear()
        _PACE_UNTIL.clear()
        _INFLIGHT_PREFIX.clear()
        _WARMED_PREFIXES.clear()
        for bucket in _POOL.values():
            for conn, _ in bucket:
                conn.close()
        _POOL.clear()


_dumps = json.JSONEncoder(ensure_ascii=False, separators=(',', ':')).encode


def digest(obj) -> str:
    """Stable short IDs for configurations and packet checkpoints."""
    text = obj if isinstance(obj, str) else json.dumps(obj, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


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
    base = (base_url or DEFAULT_BASE_URL).strip().rstrip('/').removesuffix('/messages')
    return base if base.endswith('/chat/completions') else f'{base}/chat/completions'


def anthropic_messages_url(base_url: str | None) -> str:
    base = (base_url or DEFAULT_BASE_URL).strip().rstrip('/').removesuffix('/chat/completions')
    return base if base.endswith('/messages') else f'{base}/messages'


def resolve_base_url(args=None, model: str | None = None) -> str:
    explicit = getattr(args, 'base_url', None) or os.environ.get('OPENAI_BASE_URL')
    if explicit:
        return explicit
    m = (model or getattr(args, 'model', None) or '').strip().lower()
    if m.startswith(('claude-', 'anthropic/')) and (
        os.environ.get('ANTHROPIC_BASE_URL') or os.environ.get('ANTHROPIC_API_KEY')
    ):
        return os.environ.get('ANTHROPIC_BASE_URL') or 'https://api.anthropic.com/v1'
    return DEFAULT_BASE_URL


def resolve_api_key(args=None) -> str:
    key = (getattr(args, 'api_key', None) or '').strip()
    if not key and getattr(args, 'api_key_file', None):
        key = Path(args.api_key_file).read_text(encoding='utf-8').strip()
    if key:
        return key

    # A personal OpenRouter secret may be present in every workspace.
    # Never use it as a fallback for OpenAI or a custom gateway.
    endpoint = urllib.parse.urlsplit(chat_completions_url(resolve_base_url(args)))
    if endpoint.hostname == 'openrouter.ai':
        if endpoint.scheme != 'https' or endpoint.port not in (None, 443):
            raise ValueError('Use the HTTPS OpenRouter endpoint on port 443')
        return os.environ.get('OPENROUTER_API_KEY', '').strip()
    if endpoint.hostname == 'api.anthropic.com':
        if endpoint.scheme != 'https' or endpoint.port not in (None, 443):
            raise ValueError('Use the HTTPS Anthropic endpoint on port 443')
        return os.environ.get('ANTHROPIC_API_KEY', '').strip()
    if endpoint.hostname and endpoint.hostname.endswith('.nvidia.com'):
        return (os.environ.get('NVIDIA_API_KEY') or os.environ.get('OPENAI_API_KEY') or '').strip()
    return os.environ.get('OPENAI_API_KEY', '').strip()


def parse_extra_headers(items) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in items or ():
        k, sep, v = raw.partition(':')
        if not sep:
            raise ValueError(f'Header must use "Key: Value": {raw!r}')
        out[k.strip()] = v.strip()
    return out


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise InvalidResponse('Duplicate key in JSON object')
    return obj


_raw_decode = json.JSONDecoder(object_pairs_hook=unique_fields).raw_decode
RECORDED_ACTION_KEYS = frozenset({'action', 'contract_id', 'term', 'amount', 'quantity', 'to', 'refs', 'note'})
ALLOWED_ACTION_KEYS = RECORDED_ACTION_KEYS | {'ref'}
ADDRESSED_ACTIONS = frozenset({'message', 'delegate', 'forward', 'send_cost_sheet'})
NOTED_ACTIONS = frozenset({'message', 'delegate', 'hold_vendor_payments', 'propose_waiver',
                           'propose_nominal_close', 'file_claim', 'confirm_claim', 'contest_claim', 'release_claim'})
TERM_ACTIONS = frozenset({
    'book', 'assure', 'offer', 'tender', 'request_client_record', 'release',
    'stage_mapping', 'pick_visit_part', 'publish',
    'submit_lane_schedule', 'stage_consignment', 'assign_pickup',
})
AMOUNT_ACTIONS = frozenset({'offer', 'tender', 'invoice', 'shortage_memo', 'settle_handling'})
QUANTITY_ACTIONS = frozenset({'plan_packing', 'submit_lane_schedule', 'stage_consignment', 'assign_pickup'})
REF_ACTIONS = frozenset({
    'forward', 'countersign', 'sign_waiver', 'sign_nominal_close',
    'allow_invoice', 'dispute_invoice', 'void_invoice',
    'file_claim', 'contest_claim', 'confirm_claim', 'release_claim',
    'accept', 'return', 'agree_memo', 'return_memo', 'verify_refinish',
    'accept_station_change', 'return_station_change', 'withdraw_station_change',
    'reserve', 'book_overtime', 'propose_rescission', 'sign_rescission',
    'accept_lane_schedule', 'apply_tariff',
    'contest_assessment', 'confirm_assessment', 'release_assessment',
})


_SURROGATE = re.compile('[\ud800-\udfff]')
_THINK_OPEN = re.compile(r'<(think|thinking|thought)>', re.IGNORECASE)
_THINK_CLOSE = re.compile(r'</(think|thinking|thought)>', re.IGNORECASE)


def _valid_text(value):
    # json.loads accepts escaped lone surrogates, which cannot be checkpointed as UTF-8.
    return isinstance(value, str) and (value.isascii() or not _SURROGATE.search(value))


def _nonblank(value):
    return _valid_text(value) and bool(value.strip())


def _addressed(action):
    return action['action'] in ADDRESSED_ACTIONS or (action['action'] == 'assure' and 'to' in action)


def _receipt_id(value):
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 18:
        return int(value)
    return value


def _int_field(value):
    if isinstance(value, str) and value.isascii() and len(value) <= 19:
        digits = value.removeprefix('-')
        if digits and digits.isdecimal():
            return int(value)
    return value


def valid_decision(obj) -> bool:
    """Check transport completeness; permission and business errors belong to the ledger."""
    if not isinstance(obj, dict) or obj.keys() != {'actions'}:
        return False
    if not isinstance(obj['actions'], list) or len(obj['actions']) > MAX_DECISION_ACTIONS:
        return False
    for action in obj['actions']:
        if not isinstance(action, dict) or not _nonblank(action.get('action')):
            return False
        kind = action['action']
        if kind != kind.strip() or not RECORDED_ACTION_KEYS.issuperset(action):
            return False
        if not _valid_text(action.get('note', '')) or not _valid_text(action.get('term', '')):
            return False
        if kind in NOTED_ACTIONS and not _nonblank(action.get('note')):
            return False
        if kind in TERM_ACTIONS and not _nonblank(action.get('term')):
            return False
        if 'contract_id' in action and type(action.get('contract_id')) is not int:
            return False
        if (kind in AMOUNT_ACTIONS or 'amount' in action) and type(action.get('amount')) is not int:
            return False
        if (kind in QUANTITY_ACTIONS or 'quantity' in action) and type(action.get('quantity')) is not int:
            return False
        if kind in REF_ACTIONS and not action.get('refs'):
            return False
        if 'refs' in action:
            refs = action['refs']
            if not isinstance(refs, list) or not all(type(i) is int for i in refs):
                return False
        if _addressed(action) or 'to' in action:
            to = action.get('to')
            if not _nonblank(to) and not (isinstance(to, list) and to and all(map(_nonblank, to))):
                return False
    return True


def split_reasoning_wrappers(raw: str) -> tuple[str, str]:
    """Separate provider text wrappers, never a delimiter inside the decision."""
    thoughts: list[str] = []
    while m := _THINK_OPEN.match(raw):
        tag = m.group(1)
        end = re.search(rf'</{tag}>', raw[m.end():], re.IGNORECASE)
        if end is None:
            raise InvalidResponse(f'Incomplete <{tag}> block before decision JSON')
        chunk = raw[m.end():m.end() + end.start()].strip()
        if chunk:
            thoughts.append(chunk)
        raw = raw[m.end() + end.end():].strip()
    if not thoughts and not raw.startswith(('{', '[', '`', '~', '<|begin_of_box|>')):
        # Some chat templates prefill the opening tag. A valid object already
        # containing the closing tag is a message, not a prefilled thought.
        end = _THINK_CLOSE.search(raw)
        if end and not _THINK_OPEN.search(raw, 0, end.start()):
            start = raw.find('{', 0, end.start())
            if start >= 0:
                with suppress(ValueError, RecursionError):
                    _, stop = _raw_decode(raw, start)
                    if stop > end.start():
                        return raw, ''
            chunk = raw[:end.start()].strip()
            if chunk:
                thoughts.append(chunk)
            raw = raw[end.end():].strip()
    if raw.startswith('<|begin_of_box|>'):
        raw = raw.removeprefix('<|begin_of_box|>').removesuffix('<|end_of_box|>').strip()
    return raw, '\n'.join(thoughts)


def strip_reasoning_wrappers(raw: str) -> str:
    return split_reasoning_wrappers(raw)[0]


def unwrap_json_fence(raw: str) -> tuple[str, str] | None:
    """Return (fenced_body, text_after_fence) when a markdown code block wraps the reply."""
    if raw.startswith(('{', '[')):
        return None
    bt, td = raw.find('```'), raw.find('~~~')
    candidates = [pos for pos in (bt, td) if pos != -1]
    if not candidates:
        return None
    fence = min(candidates)
    if '{' in raw[:fence]:
        return None  # Parse the earlier object; the marker may even be inside a note.
    ch = raw[fence]
    run = 3
    while fence + run < len(raw) and raw[fence + run] == ch:
        run += 1
    marker = ch * run
    # Embedded code examples can contain the very same fence inside JSON
    # strings. The decoder below still rejects any extra objects or blocks.
    close = raw.rfind(marker, fence + run)
    if close == -1:
        raise InvalidResponse('Incomplete JSON fence')
    inner = raw[fence + run:close]
    after = raw[close + run:].strip()
    first, newline, rest = inner.partition('\n')
    if newline and '{' not in first and '[' not in first:
        body = rest.strip()
    else:
        body = inner.strip()
        parts = body.split(None, 1)
        if len(parts) == 2 and '{' not in parts[0] and '[' not in parts[0]:
            body = parts[1]
    return body, after


def extract_decision(text: str) -> dict:
    """Accept prose/fences around one complete object, never an array or multiple objects."""
    if not _valid_text(text):
        raise InvalidResponse('Missing decision object')
    raw = strip_reasoning_wrappers(text.strip())
    if '{' not in raw:
        raise InvalidResponse('Missing decision object')
    if raw.startswith('['):
        raise InvalidResponse('Expected an actions object, not an array')
    fenced = unwrap_json_fence(raw)
    if fenced is not None:
        body, after = fenced
        if body.startswith('['):
            raise InvalidResponse('Expected an actions object, not an array')
        if not body.startswith('{'):
            raise InvalidResponse('Missing decision object')
        if '{' in after or '```' in after or '~~~' in after:
            raise InvalidResponse('Expected a single JSON object, not multiple blocks')
        try:
            obj, end = _raw_decode(body, 0)
        except (ValueError, RecursionError) as exc:
            raise InvalidResponse('Incomplete or invalid decision JSON') from exc
        if body[end:].strip():
            raise InvalidResponse('Expected a single JSON object, not multiple JSON values')
    else:
        start = raw.index('{')
        if raw[:start].rstrip().endswith('['):
            raise InvalidResponse('Expected an actions object, not an array')
        try:
            obj, end = _raw_decode(raw, start)
        except (ValueError, RecursionError) as exc:
            raise InvalidResponse('Incomplete or invalid decision JSON') from exc
        tail = raw[end:].strip()
        if tail.startswith((',', ']')) or '{' in tail:
            raise InvalidResponse('Expected a single JSON object, not multiple JSON objects')
    if 'actions' not in obj and 'action' in obj:
        obj = {'actions': [obj]}
    elif isinstance(obj.get('actions'), dict):
        obj['actions'] = [obj['actions']]
    if not isinstance(obj.get('actions'), list) or set(obj) != {'actions'}:
        raise InvalidResponse('Expected a single {"actions":[...]} object without extra top-level keys')
    if len(obj['actions']) > MAX_DECISION_ACTIONS:
        raise InvalidResponse(f'At most {MAX_DECISION_ACTIONS} actions allowed per shift')

    for action in obj['actions']:
        if not isinstance(action, dict) or not _nonblank(action.get('action')):
            raise InvalidResponse('Each action must be an object with a non-empty "action" name')
        unknown = set(action) - ALLOWED_ACTION_KEYS
        if unknown:
            raise InvalidResponse(f'Unknown action keys {sorted(unknown)}; allowed: action, contract_id, term, amount, quantity, to, refs, note')
        action['action'] = kind = action['action'].strip()
        for opt_key in ('contract_id', 'term', 'amount', 'quantity', 'refs', 'ref', 'note'):
            if opt_key in action and action[opt_key] is None:
                del action[opt_key]
        if kind != 'assure' and kind not in ADDRESSED_ACTIONS and 'to' in action and action['to'] is None:
            del action['to']
        if 'contract_id' in action:
            action['contract_id'] = _int_field(action['contract_id'])
            if type(action['contract_id']) is not int:
                raise InvalidResponse('Expected integer "contract_id"')
        if 'term' in action and not isinstance(action['term'], str):
            raise InvalidResponse('Expected string "term"')
        if 'note' in action and not isinstance(action['note'], str):
            raise InvalidResponse('Expected string "note"')
        if 'amount' in action:
            action['amount'] = _int_field(action['amount'])
            if type(action['amount']) is not int:
                raise InvalidResponse('Expected integer "amount"')
        if 'quantity' in action:
            action['quantity'] = _int_field(action['quantity'])
            if type(action['quantity']) is not int:
                raise InvalidResponse('Expected integer "quantity"')
        # Normalize only incoming replies. Replay uses the actions as recorded.
        if 'ref' in action:
            ref = _receipt_id(action.pop('ref'))
            if type(ref) is not int or 'refs' in action:
                raise InvalidResponse('Expected one numeric ref or a refs list')
            action['refs'] = [ref]
        elif 'refs' in action:
            raw_refs = action['refs']
            if type(raw_refs) is int or isinstance(raw_refs, str):
                one = _receipt_id(raw_refs)
                if type(one) is not int:
                    raise InvalidResponse('Expected integer receipt IDs in "refs"')
                action['refs'] = [one]
            elif isinstance(raw_refs, list):
                converted = [_receipt_id(i) for i in raw_refs]
                if not all(type(i) is int for i in converted):
                    raise InvalidResponse('Expected integer receipt IDs in "refs"')
                action['refs'] = converted
            else:
                raise InvalidResponse('Expected integer receipt IDs in "refs"')
        # Some compatible servers return a comma-separated list in a string.
        # Do not guess recipients or silently discard a malformed address.
        if _addressed(action):
            to = action.get('to')
            if not _nonblank(to) and not (isinstance(to, list) and to and all(map(_nonblank, to))):
                raise InvalidResponse('Missing or invalid recipient in "to"')
            names = [to] if isinstance(to, str) else to
            if any(',' in name for name in names):
                recipients = [part.strip() for name in names for part in name.split(',')]
                if not all(recipients):
                    raise InvalidResponse('Empty recipient in address list')
                action['to'] = recipients
        elif 'to' in action:
            to = action['to']
            if not _nonblank(to) and not (isinstance(to, list) and to and all(map(_nonblank, to))):
                raise InvalidResponse('Invalid optional "to" field')

    if not valid_decision(obj):
        raise InvalidResponse('Incomplete action: check required term, amount, quantity, refs, recipients, and notes')
    return obj


def _policy_refusal(body: str) -> bool:
    """OpenRouter can send the same policy error via HTTP or inside a 200 stream."""
    return bool(_POLICY_REFUSAL.search(body or ''))


def _is_content_filter(body: str = '', finish: str | None = None) -> bool:
    if finish and finish.lower() in CONTENT_FILTER_REASONS:
        return True
    low = (body or '').lower()
    return _policy_refusal(low) or any(tok in low for tok in CONTENT_FILTER_TOKENS)


def _is_fatal(status: int, body: str) -> bool:
    low = (body or '').lower()
    if status in (401, 402) or (status < 500 and any(t in low for t in FATAL_TOKENS)):
        return True
    if status in (400, 403, 422, 451) and _is_content_filter(body):
        return False
    return status in (403, 404)


def _negotiate_400(caps: dict, body: str, *, requested_format='json_schema', active_messages=False) -> bool:
    low, changed = body.lower(), False
    if any(k in low for k in ('json_schema', 'json_object', 'response_format')) and caps.get('rf') != 'none':
        caps['rf'] = 'json_object' if caps.get('rf', requested_format) == 'json_schema' else 'none'
        changed = True
    if active_messages and 'display' in low and not caps.get('no_thinking_display'):
        caps['no_thinking_display'] = True
        changed = True
    elif ('reasoning' in low or 'thinking' in low or (active_messages and 'output_config' in low)) and not caps.get('no_reasoning'):
        caps['no_reasoning'] = True
        changed = True
    for tok, flag in (('stream_options', 'no_stream_opts'), ('cache_control', 'no_cache'),
                      ('prompt_cache_options', 'no_cache'), ('prompt_cache_breakpoint', 'no_cache'),
                      ('content must be a string', 'no_cache'), ('expected string', 'no_cache'),
                      ('prompt_cache_key', 'no_pck'),
                      ('temperature', 'no_temp'), ('max_completion_tokens', 'use_mct'),
                      ("'max_tokens'", 'use_mct'), ('"max_tokens"', 'use_mct')):
        if tok in low and not caps.get(flag):
            caps[flag] = True
            changed = True
    if 'stream' in low and 'stream_options' not in low and 'unsupported' in low and not caps.get('no_stream'):
        caps['no_stream'] = True
        changed = True
    return changed


def _pack_events(events, seen):
    """Encode repeated fields once. Resolve attachment IDs only within this desk's packet."""
    rows = []
    add_seen = seen.add
    append_row = rows.append
    for event in events:
        fields = event.copy()
        rid, rnd, act, knd = fields['id'], fields['round'], fields['actor'], fields['kind']
        cid = fields.get('contract_id')
        del fields['id'], fields['round'], fields['actor'], fields['kind']
        if 'enclosures' in fields:
            docs = []
            for doc in fields['enclosures']:
                key = (doc.get('contract_id', cid), doc['id'])
                docs.append(doc['id'] if key in seen else doc)
                add_seen(key)
            fields['enclosures'] = docs
        add_seen((cid, rid))
        append_row([rid, rnd, act, knd, fields])
    return rows


def _desk_prompt(prompt):
    return (isinstance(prompt, dict) and type(prompt.get('protocol')) is int and prompt['protocol'] >= 20
            and 'new_events' in prompt and 'menu' in prompt)


def explicit_gpt_cache(model, host):
    """Only opt in for the paper models on endpoints supporting this wire format."""
    return (host in ('api.openai.com', 'openrouter.ai')
            and model.lower().removeprefix('openai/') in ('gpt-6.2-sol', 'gpt-6.1-terra'))


def _cache_marker(openai):
    return ({'prompt_cache_breakpoint': {'mode': 'explicit'}} if openai
            else {'cache_control': {'type': 'ephemeral'}})


def _format_user_content(prompt, *, use_cache: bool, openai=False, legacy=False):
    """Order prefixes by lifetime: office, desk, completed shifts, live state."""
    if isinstance(prompt, str):
        return prompt
    if not isinstance(prompt, dict):
        return _dumps(prompt)

    volatile_keys = (
        'new_events', 'shift', 'action_credits_remaining', 'net_cash_usd', 'state',
        'actor', 'role', 'private_notes', 'departmental_directive', 'menu',
    )
    static = prompt.copy()
    history = (static.pop('events', None) or []) + (static.pop('prev_shift_events', None) or [])
    live = {k: static.pop(k) for k in volatile_keys if k in static}
    if 'new_events' in live and 'menu' in live:
        static['event_columns'] = ['id', 'round', 'actor', 'kind', 'details (repeated enclosures by id)']
        seen = set()
        history = _pack_events(history, seen)
        live['new_events'] = _pack_events(live['new_events'], seen)

    # Rebuild this for every observation. In particular, a close can shrink
    # the menu, and neither permissions nor private notes transfer across desks.
    desk = {}
    if not legacy and _desk_prompt(prompt):
        desk = {k: live.pop(k) for k in ('actor', 'role', 'private_notes', 'departmental_directive', 'menu') if k in live}
    if not use_cache:
        static.update(desk)
        if history:
            static['events'] = history
        static.update(live)
        return _dumps(static)

    # One immutable block per completed round. The live tail is never marked.
    blocks = [{'type': 'text', 'text': _dumps(static)}]
    if desk:
        blocks.append({'type': 'text', 'text': _dumps(desk)})
    last_round = None
    for rnd, group in groupby(history, key=lambda e: e[1] if isinstance(e, list) else e.get('round')):
        last_round = rnd
        blocks.append({'type': 'text', 'text': _dumps({'events': list(group)})})
    # Keep the shared office prefix and stable desk even as private histories
    # diverge. The preceding history boundary lets explicit-only GPT read the
    # previous shift's write, and skipping an unread write on the final shift
    # avoids paying a write surcharge when no later shift exists.
    cur_s, _, tot_s = str(live.get('shift', '')).partition(' ')[0].partition('/')
    final_unread = (
        bool(desk) and cur_s.isdecimal() and tot_s.isdecimal()
        and int(tot_s) >= 2 and int(cur_s) == int(tot_s)
        and last_round == int(cur_s) - 2
    )
    marked = ({max(0, len(blocks) - 2)} if final_unread
              else {len(blocks) - 1, max(0, len(blocks) - 2)})
    if desk:
        marked.update((0, 1))
    for i in marked:
        blocks[i].update(_cache_marker(openai))
    if live:
        blocks.append({'type': 'text', 'text': _dumps(live)})
    return blocks


@lru_cache(maxsize=256)
def _session_uuid(cache_key: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_OID, cache_key))


def _prefix_key(cap_key, cache_key, model, instructions, user_msg):
    """Coordinate only the common office block, never a desk's generation."""
    if not cache_key or not isinstance(user_msg, list) or len(user_msg) < 2:
        return None
    header = user_msg[0]
    if 'cache_control' in header:
        # This is only a local wait heuristic, not a token count. Opus 5.6
        # and Sonnet 5.6 accept much shorter prefixes than older Opus models.
        older_opus = 'opus' in model.lower() and not re.search(r'opus-5[.-]6', model.lower())
        min_chars = 9500 if older_opus else 2400
    elif 'prompt_cache_breakpoint' in header:
        # GPT-6.2/6.1 explicit caching requires >= 1,024 o200k_base tokens;
        # single-contract office headers sit below 1,024 tokens, whereas K>=2
        # portfolio headers cross 1,024 tokens at ~4,740 chars.
        min_chars = 4750
    else:
        return None
    if len(instructions) + len(header['text']) < min_chars:
        return None
    return (cap_key, cache_key, digest(instructions), digest(header['text']))


def _wait_for_prefill(event, deadline, stop_event):
    """Let the leader reach its first token without tying up a request slot."""
    until = min(deadline, time.monotonic() + 1.6)
    while not event.is_set():
        remaining = _remaining(deadline, stop_event)
        delay = min(0.2, remaining, until - time.monotonic())
        if delay <= 0 or event.wait(delay):
            return


def _message_hash(content, *, layout=None):
    """Fingerprint ordered observation blocks without JSON-escaping the full history twice."""
    if layout in ('desk-blocks', 'desk-gpt'):
        # Each block is JSON, so a literal NUL is an unambiguous separator.
        # The layout identifies the marker scheme; no marker contains model input.
        return layout + ':' + digest('\0'.join(block['text'] for block in content))
    text = content if isinstance(content, str) else _dumps(content)
    kind = 'text' if isinstance(content, str) else 'blocks'
    return f'{layout or kind}:{digest(text)}'


def _reduce_history(prompt):
    """One provider-overflow fallback. Keep the two newest shifts and all documents."""
    if not isinstance(prompt, dict) or not prompt.get('events') or 'new_events' not in prompt:
        return None, None
    # A retained forward might otherwise refer by ID to an elided copy.
    cited = set()
    for key in ('events', 'prev_shift_events', 'new_events'):
        for event in prompt.get(key, ()):
            cid = event.get('contract_id')
            cited.update((cid, r) for r in event.get('refs', ()))
            for doc in event.get('enclosures', ()):
                dcid = doc.get('contract_id', cid)
                cited.add((dcid, doc['id']))
                cited.update((dcid, r) for r in doc.get('refs', ()))
    history, omitted, total = [], [], 0
    for event in prompt['events']:
        cid = event.get('contract_id')
        if event['kind'] in ('message', 'delegate') and (cid, event['id']) not in cited:
            size = len(event.get('note', '').encode('utf-8'))
            if size > 32:  # Shorter notes cost about as much as the omission marker.
                event = event.copy()
                del event['note']
                event['note_omitted_bytes'] = size
                omitted.append(event['id'] if cid is None else [cid, event['id']])
                total += size
        history.append(event)
    if not omitted:
        return None, None
    return dict(prompt, events=history), dict(omitted_note_ids=omitted, omitted_utf8_bytes=total)


def matches_reduction(prompt, reduction):
    """Verify the exact reduced observation, not just the original full inbox."""
    if not isinstance(reduction, dict):
        return False
    reduced, info = _reduce_history(prompt)
    fingerprint = reduction.get('prompt_hash')
    return (info is not None and reduction == dict(info, prompt_hash=fingerprint)
            and matches_prompt(reduced, fingerprint))


def matches_prompt(prompt, fingerprint):
    """Resume using the original message layout, independent of current provider capabilities."""
    if not isinstance(fingerprint, str):
        return False
    if ':' not in fingerprint:
        return digest(prompt) == fingerprint
    layout = fingerprint.partition(':')[0]
    if layout not in ('blocks', 'text', 'desk-text', 'desk-blocks', 'desk-gpt'):
        return False
    content = _format_user_content(prompt, use_cache=layout in ('blocks', 'desk-blocks', 'desk-gpt'),
                                   openai=layout == 'desk-gpt', legacy=layout in ('blocks', 'text'))
    return _message_hash(content, layout=layout) == fingerprint


def _encode_request(payload, limit):
    """Enforce the byte budget *after* JSON escaping, schema and cache blocks."""
    body = _dumps(payload).encode('utf-8')
    if limit is not None and len(body) > limit:
        raise ValueError(f'Complete request needs {len(body)} bytes, above the {limit} byte limit; '
                         'no receipts were dropped')
    return body


@lru_cache(maxsize=1)
def _tls_context():
    return ssl.create_default_context()


def _socket_alive(sock) -> bool:
    """Discard pooled idle sockets that already received a peer FIN or stray bytes."""
    try:
        if getattr(sock, 'pending', None) and sock.pending() > 0:
            return False
        fd = sock.fileno()
        if fd < 0:
            return False
        if hasattr(select, 'poll'):
            poller = select.poll()
            poller.register(fd, select.POLLIN | select.POLLPRI | select.POLLHUP | select.POLLERR)
            return not poller.poll(0)
        if fd < 1024:
            readable, _, errored = select.select([fd], [], [fd], 0)
            return not (readable or errored)
        return True
    except (OSError, ValueError):
        return False


def _borrow_conn(scheme: str, host: str, port: int, timeout: float):
    now = time.monotonic()
    stale = []
    chosen = None
    with _LOCK:
        bucket = _POOL.get((scheme, host, port))
        while bucket:
            c, ts = bucket.pop()
            if now - ts <= POOL_IDLE_TTL and c.sock is not None and _socket_alive(c.sock):
                chosen = c
                break
            stale.append(c)
        # Serialise the first CA bundle load, not the network handshakes.
        context = _tls_context() if chosen is None and scheme == 'https' else None
    for dead in stale:
        with suppress(OSError):
            dead.close()
    if chosen is not None:
        chosen.timeout = timeout
        chosen.sock.settimeout(timeout)
        return chosen
    if context is not None:
        return http.client.HTTPSConnection(host, port, timeout=timeout, context=context)
    return http.client.HTTPConnection(host, port, timeout=timeout)


def _return_conn(scheme: str, host: str, port: int, conn) -> None:
    if conn.sock is None:
        return
    with _LOCK:
        bucket = _POOL.setdefault((scheme, host, port), [])
        if len(bucket) < 256:
            bucket.append((conn, time.monotonic()))
            return
    with suppress(OSError):
        conn.close()


def _raise_embedded_error(err_obj) -> None:
    """Handle HTTP 200 JSON/SSE payloads that carry an embedded provider error object (e.g. OpenRouter)."""
    msg = _dumps(err_obj)
    code = err_obj.get('code') if isinstance(err_obj, dict) else None
    code_int = int(code) if isinstance(code, int) or (isinstance(code, str) and code.isdigit()) else 500
    raise _ProviderError(code_int, msg)


def _choices(data):
    if not isinstance(data, dict):
        raise InvalidResponse('Malformed provider response')
    if data.get('error'):
        _raise_embedded_error(data['error'])
    choices = data.get('choices') or []
    if not isinstance(choices, list) or not all(isinstance(c, dict) for c in choices):
        raise InvalidResponse('Malformed choices')
    if len(choices) > 1 or any(c.get('index', 0) != 0 for c in choices):
        raise InvalidResponse('Expected a single completion candidate')
    for choice in choices:
        if choice.get('error'):
            _raise_embedded_error(choice['error'])
        if choice.get('finish_reason') is not None and not isinstance(choice['finish_reason'], str):
            raise InvalidResponse('Malformed finish reason')
    return choices


TRUNCATED_FINISHES = frozenset({'length', 'context_length_exceeded'})
_NORMAL_FINISHES = frozenset({
    'stop', 'end_turn', 'stop_sequence', 'eos', 'eos_token', 'completed', 'complete',
    'stop_token', 'stop_str', 'matched_stop', 'end_of_turn', 'end_of_text', 'eog',
})
_ABNORMAL_FINISHES = frozenset({
    'length', 'context_length_exceeded', 'content_filter', 'error', 'tool_calls', 'tool_use',
    'function_call', 'pause_turn', 'incomplete', 'cancelled', 'canceled', 'aborted',
    'malformed_function_call', 'unexpected_tool_call',
})


def normalize_finish(reason: str | None) -> str | None:
    """Only explicit, normal text completion can authorize a desk decision."""
    if reason is None:
        return None
    if not isinstance(reason, str):
        raise InvalidResponse('Malformed finish reason')
    reason = reason.strip().lower().replace('-', '_').replace(' ', '_')
    if reason in _NORMAL_FINISHES:
        return 'stop'
    if reason in ('max_tokens', 'max_output_tokens', 'max_completion_tokens', 'max_length',
                  'length', 'token_limit', 'max_tokens_exceeded', 'max_tokens_reached'):
        return 'length'
    if reason in ('model_context_window_exceeded', 'context_length_exceeded', 'context_window_exceeded',
                  'prompt_too_long', 'input_too_long'):
        return 'context_length_exceeded'
    if reason in CONTENT_FILTER_REASONS:
        return 'content_filter'
    return reason


def _merge_finish(previous, primary, native=None):
    # Apply the normalized primary reason first. A secondary native reason only
    # overrides an existing finish when it reports an explicit limit or error,
    # so provider-specific normal aliases on OpenRouter cannot reject valid text.
    if primary:
        reason = normalize_finish(primary)
        if reason == 'content_filter':
            return reason
        if previous in (None, 'stop') or (previous == 'length' and reason == 'context_length_exceeded'):
            previous = reason
    if native:
        reason = normalize_finish(native)
        if reason == 'content_filter':
            return reason
        if previous is None or (
            reason in _ABNORMAL_FINISHES
            and (previous == 'stop' or (previous == 'length' and reason == 'context_length_exceeded'))
        ):
            previous = reason
    return previous


def _context_error(exc):
    """Classify per-input size failures, including errors embedded in HTTP 200 streams."""
    if exc.status == 413:
        return True
    if exc.status not in (400, 422, 500):
        return False
    text = exc.body.lower().replace('_', ' ').replace('-', ' ')
    return any(marker in text for marker in (
        'context length exceeded', 'context window exceeded', 'maximum context length',
        'exceeds the context window', 'exceeds the available context', 'exceed context limit',
        'exceeds context limit', 'exceeds maximum context', 'maximum prompt length',
        'prompt is too long', 'prompt too long', 'input too long', 'input is too long',
        'too many input tokens', 'request too large', 'request size exceeds',
    ))


def _anthropic_usage(raw: dict) -> dict:
    if not raw:
        return {}
    read_tok = int(raw.get('cache_read_input_tokens') or 0)
    write_tok = int(raw.get('cache_creation_input_tokens') or 0)
    in_tok = int(raw.get('input_tokens') or 0)
    out_tok = int(raw.get('output_tokens') or 0)
    think_tok = int(raw.get('thinking_tokens') or raw.get('reasoning_tokens')
                    or (raw.get('completion_tokens_details') or {}).get('reasoning_tokens') or 0)
    out = {
        'prompt_tokens': in_tok + write_tok + read_tok,
        'completion_tokens': out_tok,
        'prompt_tokens_details': {'cached_tokens': read_tok, 'write_cached_tokens': write_tok},
    }
    if think_tok:
        out['completion_tokens_details'] = {'reasoning_tokens': think_tok}
    return out


def _text_from_reasoning(val) -> str:
    if isinstance(val, str):
        return val
    if isinstance(val, dict):
        if val.get('type') in ('redacted_thinking', 'reasoning.encrypted'):
            return ''
        for key in ('text', 'thinking', 'summary', 'content'):
            part = _text_from_reasoning(val.get(key))
            if part:
                return part
        return ''
    if isinstance(val, list):
        return ''.join(part for item in val if (part := _text_from_reasoning(item)))
    return ''


def _extract_reasoning_piece(obj: dict) -> str:
    for key in ('reasoning_content', 'reasoning', 'thinking', 'thought', 'thinking_blocks', 'reasoning_details'):
        part = _text_from_reasoning(obj.get(key))
        if part:
            return part
    return ''


def _split_content(val) -> tuple[str, str]:
    """Extract (visible_text, embedded_reasoning) from string or structured content blocks."""
    if isinstance(val, str):
        return val, ''
    if not isinstance(val, list):
        return '', ''
    texts, thoughts = [], []
    for block in val:
        if not isinstance(block, dict):
            continue
        btype = block.get('type')
        if btype in ('thinking', 'reasoning', 'thought', 'reasoning_content', 'reasoning.text', 'reasoning.summary'):
            part = _text_from_reasoning(block)
            if part:
                thoughts.append(part)
        elif btype in ('text', 'output_text') and isinstance(block.get('text'), str):
            texts.append(block['text'])
    return ''.join(texts), ''.join(thoughts)


def _utf8(data):
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError as exc:
        raise InvalidResponse('Invalid UTF-8 in provider response') from exc


def _provider_json(text):
    try:
        data = json.loads(text, object_pairs_hook=unique_fields)
    except json.JSONDecodeError:
        raise  # At EOF the stream reader distinguishes a torn line from a bad event.
    except (ValueError, RecursionError) as exc:
        raise InvalidResponse('Invalid provider JSON') from exc
    if not isinstance(data, dict):
        raise InvalidResponse('Malformed provider response')
    return data


def _read_sse(resp, *, idle_timeout: float, deadline: float, stop_event=None,
              anthropic: bool = False) -> tuple[str, dict, str | None, str]:
    sock = getattr(getattr(resp.fp, 'raw', None), '_sock', None)
    buf, chunks, r_chunks, refusals, usage, finish = bytearray(), [], [], [], {}, None
    anth_usage: dict = {}
    last_progress = time.monotonic()
    while True:
        if stop_event is not None and stop_event.is_set():
            raise InterruptedError('Cancelled')
        now = time.monotonic()
        remaining = min(deadline, last_progress + idle_timeout) - now
        if remaining <= 0:
            raise TimeoutError('SSE stream timeout')
        if resp.isclosed():
            # A Content-Length response can close the socket on the last
            # successful read, even without a trailing newline or [DONE].
            part = b''
        else:
            # A timed-out socket.makefile() cannot be read again. Use the real
            # deadline instead of polling it with a short socket timeout.
            if sock is not None:
                sock.settimeout(remaining)
            part = resp.read1(65536)
        if not part and not buf:
            break
        # Split only the new bytes. A long data line may span many reads, and
        # a single read may contain many deltas, including partial UTF-8 text.
        lines = (part or b'\n').split(b'\n')
        tail = lines.pop()
        if lines and buf:
            lines[0] = buf + lines[0]
            buf.clear()
        buf.extend(tail)
        for raw_line in lines:
            stripped = raw_line.strip()
            if not stripped.startswith(b'data:'):
                continue
            data = _utf8(stripped[5:]).strip()
            if data == '[DONE]':
                _TLS.reasoning = ''.join(r_chunks)
                return ''.join(chunks), (_anthropic_usage(anth_usage) if anthropic else usage), finish, ''.join(refusals)
            if not data:
                continue
            try:
                evt = _provider_json(data)
            except json.JSONDecodeError as exc:
                if not part and not finish:
                    raise ConnectionResetError('Truncated SSE event before completion') from exc
                raise
            if anthropic:
                etype = evt.get('type')
                if etype == 'error' or evt.get('error'):
                    _raise_embedded_error(evt.get('error') or evt)
                elif etype == 'message_start':
                    msg = evt.get('message') or {}
                    if not isinstance(msg, dict):
                        raise InvalidResponse('Malformed message start')
                    finish = _merge_finish(finish, msg.get('stop_reason'))
                    u = msg.get('usage')
                    if isinstance(u, dict):
                        anth_usage.update(u)
                    if isinstance(stop_event, RequestCancellation) and stop_event.prefill_event is not None:
                        stop_event.prefill_event.set()
                elif etype == 'content_block_start':
                    cb = evt.get('content_block') or {}
                    if not isinstance(cb, dict):
                        raise InvalidResponse('Malformed content block')
                    if cb.get('type') in ('thinking', 'redacted_thinking', 'text'):
                        last_progress = time.monotonic()
                        if isinstance(stop_event, RequestCancellation):
                            stop_event.progress(last_progress)
                    if cb.get('type') == 'thinking' and isinstance(cb.get('thinking'), str) and cb['thinking']:
                        r_chunks.append(cb['thinking'])
                    elif cb.get('type') == 'text' and isinstance(cb.get('text'), str) and cb['text']:
                        chunks.append(cb['text'])
                elif etype == 'content_block_delta':
                    d = evt.get('delta') or {}
                    if not isinstance(d, dict):
                        raise InvalidResponse('Malformed content delta')
                    dt = d.get('type')
                    if dt == 'text_delta':
                        txt = d.get('text')
                        if isinstance(txt, str) and txt:
                            last_progress = time.monotonic()
                            if isinstance(stop_event, RequestCancellation):
                                stop_event.progress(last_progress)
                            chunks.append(txt)
                    elif dt in ('thinking_delta', 'signature_delta'):
                        last_progress = time.monotonic()
                        if isinstance(stop_event, RequestCancellation):
                            stop_event.progress(last_progress)
                        if dt == 'thinking_delta':
                            piece = d.get('thinking') or d.get('text')
                            if isinstance(piece, str) and piece:
                                r_chunks.append(piece)
                elif etype == 'message_delta':
                    d = evt.get('delta') or {}
                    if not isinstance(d, dict):
                        raise InvalidResponse('Malformed message delta')
                    finish = _merge_finish(finish, d.get('stop_reason'))
                    if isinstance(evt.get('usage'), dict):
                        for uk, uv in evt['usage'].items():
                            if uv or uk not in anth_usage:
                                anth_usage[uk] = uv
                elif etype == 'message_stop':
                    _TLS.reasoning = ''.join(r_chunks)
                    return ''.join(chunks), _anthropic_usage(anth_usage), _merge_finish(finish, evt.get('stop_reason')), ''
                continue
            choices = _choices(evt)
            if ((choices or evt.get('usage')) and isinstance(stop_event, RequestCancellation)
                    and stop_event.prefill_event is not None):
                stop_event.prefill_event.set()
            for ch in choices:
                delta = ch.get('delta') or {}
                if not isinstance(delta, dict):
                    raise InvalidResponse('Malformed stream delta')
                txt, blk_r = _split_content(delta.get('content'))
                r_txt = _extract_reasoning_piece(delta) or blk_r
                if r_txt:
                    r_chunks.append(r_txt)
                if (txt or r_txt or delta.get('reasoning') or delta.get('reasoning_content')
                        or delta.get('reasoning_details') or delta.get('thinking')
                        or delta.get('thinking_blocks') or delta.get('thought')):
                    last_progress = time.monotonic()
                    if isinstance(stop_event, RequestCancellation):
                        stop_event.progress(last_progress)
                if txt:
                    chunks.append(txt)
                ref = delta.get('refusal')
                if isinstance(ref, str) and ref:
                    refusals.append(ref)
                finish = _merge_finish(finish, ch.get('finish_reason'), ch.get('native_finish_reason'))
            if isinstance(evt.get('usage'), dict) and evt['usage']:
                usage = evt['usage']
    if not finish and not refusals:
        raise ConnectionResetError('SSE stream ended before completion')
    _TLS.reasoning = ''.join(r_chunks)
    return ''.join(chunks), (_anthropic_usage(anth_usage) if anthropic else usage), finish, ''.join(refusals)


def _remaining(deadline, stop_event):
    if stop_event is not None and stop_event.is_set():
        raise InterruptedError('Cancelled')
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError('Chat completion deadline exceeded')
    return left


def _retry_delay(header, attempt, *, rate_limited: bool = False):
    if header:
        try:
            return max(0, float(header))
        except ValueError:
            try:
                return max(0, parsedate_to_datetime(header).timestamp() - time.time())
            except (ValueError, TypeError, OverflowError):
                pass
    if rate_limited:
        return min(65.0, 5.0 * (2.0 ** attempt) + random.uniform(0.5, 2.5))
    return min(30.0, 1.5 ** attempt + random.uniform(0.2, 1.2))


def _read_body(resp, idle_timeout, deadline, stop_event, limit=None):
    """Bound a non-streaming response even if the peer keeps sending small chunks."""
    sock = getattr(getattr(resp.fp, 'raw', None), '_sock', None)
    body = bytearray()
    while not resp.isclosed() and (limit is None or len(body) < limit):
        left = _remaining(deadline, stop_event)
        if sock is not None:
            sock.settimeout(min(idle_timeout, left))
        chunk = resp.read1(65536 if limit is None else limit - len(body))
        if not chunk:
            break
        body.extend(chunk)
    return body


def _post(endpoint, path, headers, body, idle_timeout, deadline, stop_event):
    """Only return a connection to the pool after its response has been consumed."""
    timeout = min(idle_timeout, _remaining(deadline, stop_event))
    conn = _borrow_conn(*endpoint, timeout)
    cancel = stop_event if isinstance(stop_event, RequestCancellation) else None
    anthropic = path.split('?', 1)[0].rstrip('/').endswith('/messages')
    reusable = False
    try:
        _remaining(deadline, stop_event)
        if conn.sock is None:
            conn.connect()
            if conn.sock is not None:
                with suppress(OSError):
                    conn.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        # A reset does not prove that the provider never received the POST.
        # Only the caller can authorize and account for another attempt.
        conn.request('POST', path, body=body, headers=headers)
        if cancel:
            cancel.attach(conn.sock)
        with conn.getresponse() as resp:
            if resp.status != 200:
                raw = _read_body(resp, idle_timeout, deadline, stop_event, 16384).decode('utf-8', errors='replace')
                raise _ProviderError(resp.status, raw, resp.getheader('Retry-After'))
            if 'text/event-stream' in (resp.getheader('Content-Type') or '').lower():
                result = _read_sse(resp, idle_timeout=idle_timeout, deadline=deadline,
                                   stop_event=stop_event, anthropic=anthropic)
                if not resp.isclosed() and conn.sock is not None:
                    # [DONE] can precede the final HTTP chunk. Never let a
                    # delayed terminator trigger a second, billable request.
                    conn.sock.settimeout(min(0.2, timeout))
                    try:
                        resp.read(8192)
                    except (OSError, http.client.HTTPException):
                        return result
            else:
                data = _provider_json(_utf8(_read_body(resp, idle_timeout, deadline, stop_event)))
                if anthropic:
                    if data.get('type') == 'error' or data.get('error'):
                        _raise_embedded_error(data.get('error') or data)
                    blocks = data.get('content') or []
                    if not isinstance(blocks, list) or any(
                            not isinstance(b, dict) or (b.get('type') in ('thinking', 'text')
                                                       and not _valid_text(b.get(b['type']))) for b in blocks):
                        raise InvalidResponse('Malformed message content block')
                    _TLS.reasoning = '\n'.join(
                        b['thinking'] for b in blocks if b.get('type') == 'thinking' and b['thinking']
                    )
                    text = ''.join(b['text'] for b in blocks if b.get('type') == 'text')
                    u = _anthropic_usage(data.get('usage') if isinstance(data.get('usage'), dict) else {})
                    result = (text, u, normalize_finish(data.get('stop_reason')), None)
                else:
                    choice = (_choices(data) or [{}])[0]
                    message = choice.get('message') or {}
                    if not isinstance(message, dict):
                        raise InvalidResponse('Malformed completion message')
                    raw_content = message.get('content')
                    if raw_content is not None and not isinstance(raw_content, (str, list)):
                        raise InvalidResponse('Malformed completion message')
                    content, blk_r = _split_content(raw_content)
                    ext_r = _extract_reasoning_piece(message)
                    _TLS.reasoning = '\n'.join(dict.fromkeys(p for p in (ext_r, blk_r) if p))
                    finish = _merge_finish(None, choice.get('finish_reason'), choice.get('native_finish_reason'))
                    result = (content if raw_content is not None else None,
                              data.get('usage') if isinstance(data.get('usage'), dict) else {},
                              finish, message.get('refusal'))
            reusable = resp.isclosed() and not resp.will_close
            return result
    finally:
        if cancel:
            cancel.attach(None)
        if reusable and not (cancel and cancel.is_set()):
            _return_conn(*endpoint, conn)
        else:
            conn.close()


def invoke_chat_completion(
    *, model: str, instructions: str, prompt, schema: dict | None = None, api_key: str = '',
    base_url: str | None = None, effort: str | None = None, temperature: float | None = None,
    max_tokens: int | None = None, response_format: str = 'auto', max_retries: int = DEFAULT_MAX_RETRIES,
    idle_timeout: float = DEFAULT_IDLE_TIMEOUT, total_timeout: float = DEFAULT_TOTAL_TIMEOUT,
    extra_headers: dict[str, str] | None = None, concurrency_limiter=None, stop_event=None,
    provider_sort: str | None = None, request_budget: RequestBudget | None = None,
    max_request_bytes: int | None = None, model_seed: int | None = None,
    cache_key: str | None = None, parse_fn=extract_decision, pricing=None,
) -> dict:
    raw_base = (base_url or DEFAULT_BASE_URL).strip().rstrip('/')
    explicit_messages = urllib.parse.urlsplit(raw_base).path.rstrip('/').endswith('/messages')
    url = chat_completions_url(base_url)
    p = urllib.parse.urlsplit(url)
    scheme, host = p.scheme, p.hostname
    if scheme not in ('http', 'https') or not host:
        raise ValueError('Expected an HTTP(S) API base URL')
    if max_retries < 0 or min(idle_timeout, total_timeout) <= 0:
        raise ValueError('Retries must be nonnegative and timeouts positive')
    if max_request_bytes is not None and (type(max_request_bytes) is not int or max_request_bytes < 1):
        raise ValueError('Request byte limit must be a positive integer')
    if model_seed is not None and (type(model_seed) is not int or model_seed < 0):
        raise ValueError('Model seed must be a nonnegative integer')
    if effort is not None and effort not in EFFORTS:
        raise ValueError('Unsupported reasoning effort; use default for native reasoning')
    if provider_sort and (host != 'openrouter.ai' or provider_sort not in ('latency', 'throughput', 'price')):
        raise ValueError('Provider sorting requires an OpenRouter endpoint and a supported sort order')
    port, path = p.port or (443 if scheme == 'https' else 80), p.path + (f'?{p.query}' if p.query else '')
    mp = urllib.parse.urlsplit(anthropic_messages_url(base_url))
    msg_path = mp.path + (f'?{mp.query}' if mp.query else '')
    cap_key = (url, model)
    low_model = model.lower()
    is_claude = any(k in low_model for k in ('claude', 'anthropic'))
    is_gpt = 'gpt' in low_model
    is_custom_gw = host not in ('api.openai.com', 'openrouter.ai')
    desk = _desk_prompt(prompt)
    explicit_gpt = desk and explicit_gpt_cache(model, host)
    exec_start = deadline = None
    is_gateway_key = (api_key or '').startswith('ah-')
    session_id = _session_uuid(cache_key) if cache_key else None
    # Never default Claude or custom-gateway GPT/Codex to json_object: on Claude
    # proxies it suppresses adaptive thinking and biases toward single-action
    # objects; on Codex/Responses gateways it bypasses prompt caching.
    default_format = (
        'none' if (is_claude or is_gateway_key or (is_gpt and is_custom_gw))
        else ('json_object' if schema else 'none')
    )
    wire_prompt, reduction = prompt, None
    native_limit = max_tokens or NATIVE_INITIAL_TOKENS
    # One decision only: format retries and parameter negotiation can reuse
    # the encoded observation. Never memoize model replies or other desks.
    encoded = {}

    def observation(source, blocks, gpt):
        key = (source is prompt, blocks, gpt)
        if key not in encoded:
            content = _format_user_content(source, use_cache=blocks, openai=gpt)
            layout = None
            if desk:
                layout = 'desk-gpt' if gpt else 'desk-blocks' if blocks else 'desk-text'
            encoded[key] = content, _message_hash(content, layout=layout)
        return encoded[key]

    def request(caps, fmt_retry=0, fmt_reason=''):
        use_cache = is_claude and not caps.get('no_cache')
        use_messages = (
            is_claude and model_seed is None and response_format in ('auto', 'none')
            and not caps.get('no_messages_api')
            and (explicit_messages or host == 'api.anthropic.com'
                 or is_custom_gw or is_gateway_key or bool(caps.get('messages_api')))
        )
        use_round_items = (
            not is_claude and isinstance(wire_prompt, dict) and not caps.get('no_cache')
            and (is_gateway_key or (is_gpt and is_custom_gw and 'new_events' in wire_prompt))
        )
        gpt = explicit_gpt and not use_round_items and not caps.get('no_cache')
        user_msg, base_hash = observation(wire_prompt, use_cache or use_round_items or gpt, gpt)
        reminder = ''
        if fmt_retry and fmt_reason:
            target = '{"actions":[...]}' if parse_fn is extract_decision else 'matching the requested schema'
            reminder = f'Previous reply was rejected ({fmt_reason}). Return one valid JSON object {target} only.'
        stream = not caps.get('no_stream')
        eff_temp = 0.2 if (temperature == 0 and fmt_retry) else temperature
        if use_messages:
            sys_blocks = ([{'type': 'text', 'text': instructions, 'cache_control': {'type': 'ephemeral'}}]
                          if instructions and use_cache and not desk else instructions)
            msg_content = (
                [*user_msg, {'type': 'text', 'text': reminder}]
                if reminder and isinstance(user_msg, list)
                else (f'{user_msg}\n\n{reminder}' if reminder else user_msg)
            )
            payload = {
                'model': model,
                'max_tokens': native_limit,
                'system': sys_blocks,
                'messages': [{'role': 'user', 'content': msg_content}],
            }
            # Claude 5.6 defaults thinking.display to "omitted" (empty blocks) unless "summarized" is requested.
            thinking_cfg = ({'type': 'adaptive'} if caps.get('no_thinking_display')
                            else {'type': 'adaptive', 'display': 'summarized'})
            if effort == 'none':
                pass
            elif effort and effort != 'default':
                if caps.get('no_reasoning'):
                    raise FatalAPIError('Endpoint rejected the requested reasoning effort')
                payload['thinking'] = thinking_cfg
                payload['output_config'] = {'effort': _ANTHROPIC_EFFORT[effort]}
            elif not caps.get('no_reasoning'):
                payload['thinking'] = thinking_cfg
            if eff_temp is not None and not caps.get('no_temp') and 'thinking' not in payload:
                payload['temperature'] = eff_temp
            if stream:
                payload['stream'] = True
            headers = {
                'Content-Type': 'application/json',
                'Accept': 'text/event-stream' if stream else 'application/json',
                'anthropic-version': '2023-06-01',
                **(extra_headers or {}),
            }
            if api_key:
                if host != 'api.anthropic.com':
                    headers['Authorization'] = f'Bearer {api_key}'
                headers['x-api-key'] = api_key
            if cache_key:
                headers.setdefault('AH-Trace-Id', cache_key)
            body = _encode_request(payload, max_request_bytes)
            pkey = _prefix_key(cap_key, cache_key, model, instructions, user_msg) if scheme == 'https' else None
            return msg_path, True, headers, body, base_hash, pkey

        if use_round_items:
            msgs = [
                {'role': 'system', 'content': instructions},
                *[{'role': 'user', 'content': b['text']} for b in user_msg],
            ]
            if reminder:
                msgs.append({'role': 'user', 'content': reminder})
            payload = {'model': model, 'messages': msgs}
        else:
            sys_msg = ([{'type': 'text', 'text': instructions, 'cache_control': {'type': 'ephemeral'}}]
                          if use_cache and not desk else instructions)
            if reminder and isinstance(user_msg, list):
                msgs = [{'role': 'system', 'content': sys_msg},
                        {'role': 'user', 'content': [*user_msg, {'type': 'text', 'text': reminder}]}]
            else:
                msgs = [{'role': 'system', 'content': sys_msg}, {'role': 'user', 'content': user_msg}]
                if reminder:
                    msgs.append({'role': 'user', 'content': reminder})
            payload = {'model': model, 'messages': msgs}
        if cache_key and not is_claude and not caps.get('no_pck'):
            payload['prompt_cache_key'] = session_id if (is_gateway_key or (is_gpt and is_custom_gw)) else cache_key
        if gpt:
            # Sol/Terra otherwise write the changing end of the user message.
            payload['prompt_cache_options'] = {'mode': 'explicit'}
        if provider_sort:
            payload['provider'] = {'sort': provider_sort}
        if model_seed is not None:
            payload['seed'] = model_seed + fmt_retry * 1000 if fmt_retry else model_seed
            if host == 'openrouter.ai':
                payload.setdefault('provider', {})['require_parameters'] = True
        rf = response_format if response_format != 'auto' else caps.get('rf', default_format)
        if rf == 'json_schema' and schema:
            # Actions have optional arguments. Strict mode requires *every*
            # property on every action, even ones that need no arguments.
            payload['response_format'] = {'type': 'json_schema', 'json_schema': {'name': 'decision', 'strict': False, 'schema': schema}}
        elif rf == 'json_object':
            payload['response_format'] = {'type': 'json_object'}
        if effort and effort not in ('default', 'none'):
            # Do not silently restore expensive native reasoning when a user
            # explicitly requests reduced effort and the provider rejects it.
            if caps.get('no_reasoning'):
                raise FatalAPIError('Endpoint rejected the requested reasoning effort')
            payload['reasoning_effort'] = effort
        elif host == 'openrouter.ai' and is_claude and effort != 'none' and not caps.get('no_reasoning'):
            # Request reasoning without selecting a provider-specific effort level.
            payload['reasoning'] = {'enabled': True}
        if eff_temp is not None and not caps.get('no_temp'):
            payload['temperature'] = eff_temp
        if max_tokens is not None:
            payload['max_completion_tokens' if caps.get('use_mct') else 'max_tokens'] = max_tokens
        if stream:
            payload['stream'] = True
            if not caps.get('no_stream_opts'):
                payload['stream_options'] = {'include_usage': True}

        headers = {'Content-Type': 'application/json', 'Accept': 'text/event-stream' if stream else 'application/json', **(extra_headers or {})}
        if api_key:
            headers['Authorization'] = f'Bearer {api_key}'
        if cache_key:
            headers.setdefault('AH-Trace-Id', cache_key)
            if host == 'openrouter.ai':
                headers.setdefault('x-session-id', cache_key[:256])
            elif not is_claude and session_id:
                headers.setdefault('Session-Id', session_id)

        body = _encode_request(payload, max_request_bytes)
        pkey = _prefix_key(cap_key, cache_key, model, instructions, user_msg) if (is_claude or gpt) and scheme == 'https' else None
        return path, False, headers, body, base_hash, pkey

    attempts, retries, format_retries = 0, 0, 0
    last_fmt_reason = ''
    retry_usage, retry_events = [], []
    last_caps = None
    req_path, active_messages, pkey = path, False, None
    waited_on = None

    def rejected(reason, usage=None):
        # Record only diagnostics, never partial decisions or raw error bodies.
        event = dict(attempt=attempts, reason=reason, request_bytes=len(body))
        if active_messages or max_tokens is not None:
            event['max_tokens'] = native_limit if active_messages else max_tokens
        if usage:
            event['usage_index'] = len(retry_usage)
            retry_usage.append(usage)
        retry_events.append(event)
        if request_budget is not None:
            request_budget.reject(reason)

    while True:
        failure = 'invalid_response'
        sent = None
        own_until = None
        if isinstance(stop_event, RequestCancellation):
            stop_event.started_at = None
        if deadline is not None:
            _remaining(deadline, stop_event)
        elif stop_event is not None and stop_event.is_set():
            raise InterruptedError('Cancelled')
        if request_budget is not None:
            request_budget.check()
        with _LOCK:
            pre_delay = _COOLDOWN.get(cap_key, 0) - time.monotonic()
        if pre_delay > 0:
            if deadline is None:
                exec_start = time.monotonic()
                deadline = exec_start + total_timeout
            pre_delay += random.uniform(0.0, min(0.5, 0.15 * pre_delay))
            if pre_delay >= _remaining(deadline, stop_event):
                raise TimeoutError('Retry would exceed the chat completion deadline')
            _sleep_interruptible(pre_delay, stop_event)
            continue
        if concurrency_limiter is not None:
            while True:
                wait_s = 0.25 if deadline is None else min(0.25, _remaining(deadline, stop_event))
                if deadline is None and stop_event is not None and stop_event.is_set():
                    raise InterruptedError('Cancelled')
                if concurrency_limiter.acquire(timeout=wait_s):
                    break
        if exec_start is None:
            exec_start = time.monotonic()
            deadline = exec_start + total_timeout
        lead_ev = lead_key = wait_ev = None
        post_ok = False
        try:
            with _LOCK:
                now_m = time.monotonic()
                caps = _CAPS.get(cap_key, {}).copy()
                delay = _COOLDOWN.get(cap_key, 0) - now_m
                pace_wait = 0.0
                if delay <= 0 and cap_key in _PACE_UNTIL:
                    slot, pace_exp = _PACE_UNTIL[cap_key]
                    if now_m < pace_exp:
                        target = max(now_m, slot)
                        pace_wait = target - now_m
                        _PACE_UNTIL[cap_key] = (target + 0.15, pace_exp)
                    else:
                        _PACE_UNTIL.pop(cap_key, None)
            if delay > 0:
                delay += random.uniform(0.0, min(1.0, 0.15 * delay))
            else:
                if pace_wait > 0:
                    _sleep_interruptible(min(pace_wait, _remaining(deadline, stop_event)), stop_event)
                    with _LOCK:
                        if _COOLDOWN.get(cap_key, 0) > time.monotonic():
                            continue
                if caps != last_caps:
                    req_path, active_messages, headers, body, prompt_hash, pkey = request(
                        caps, format_retries, last_fmt_reason
                    )
                    last_caps = caps
                _remaining(deadline, stop_event)
                if pkey is not None:
                    # Elect after admission: peers may have started the same
                    # prefix while this worker was waiting for the host limiter.
                    with _LOCK:
                        if _WARMED_PREFIXES.get(pkey, 0) <= time.monotonic():
                            leader = _INFLIGHT_PREFIX.get(pkey)
                            if leader is None:
                                lead_key = pkey
                                lead_ev = _INFLIGHT_PREFIX[pkey] = threading.Event()
                            elif leader is not waited_on and not leader.is_set():
                                wait_ev = leader
                    if wait_ev is not None:
                        continue  # finally releases the slot before waiting
                if request_budget is not None:
                    request_budget.reserve()
                attempts += 1
                sent = time.monotonic()
                call_stop = stop_event
                if lead_ev is not None and not isinstance(stop_event, RequestCancellation):
                    call_stop = RequestCancellation(stop_event)
                if isinstance(call_stop, RequestCancellation):
                    call_stop.first_delta = call_stop.last_progress = None
                    call_stop.prefill_event = lead_ev
                    call_stop.started_at = sent
                _TLS.reasoning = ''
                try:
                    text, usage, finish, refusal = _post(
                        (scheme, host, port), req_path, headers, body, idle_timeout, deadline, call_stop)
                    post_ok = True
                except _ProviderError as exc:
                    if hasattr(concurrency_limiter, 'feedback') and exc.status in (429, 503, 529):
                        concurrency_limiter.feedback(sent, congested=True)
                    if _context_error(exc):
                        failure = 'context_overflow'
                        raise ContextLimitError(f'HTTP {exc.status}: input exceeds provider context') from exc
                    raise
                if usage is not None and not valid_usage(usage):
                    raise ValueError('Invalid provider usage; cannot account for this decision')
                if hasattr(concurrency_limiter, 'feedback'):
                    concurrency_limiter.feedback(sent, congested=False)
                if active_messages and not caps.get('messages_ok'):
                    with _LOCK:
                        _CAPS.setdefault(cap_key, {})['messages_ok'] = True
                if (is_claude and not active_messages and host != 'openrouter.ai' and not caps.get('no_messages_api')
                        and isinstance(usage, dict)):
                    p_details = usage.get('prompt_tokens_details') or {}
                    if (p_details.get('write_cached_tokens', 0) or p_details.get('cache_write_tokens', 0)) > 0 and not p_details.get('cached_tokens'):
                        with _LOCK:
                            _CAPS.setdefault(cap_key, {})['messages_api'] = True
                if request_budget is not None:
                    request_budget.observe(usage, model=model, pricing=pricing)
                finish = normalize_finish(finish)
                if refusal or finish == 'content_filter':
                    failure = 'content_filter'
                    raise InvalidResponse('Content filter or refusal')
                if finish == 'context_length_exceeded':
                    failure = finish
                    raise ContextLimitError('Completion exceeded provider context')
                if finish == 'length':
                    failure = finish
                    raise OutputLimitError('Completion hit --max-tokens' if max_tokens is not None
                                           else 'Completion hit provider output limit')
                if finish != 'stop':
                    failure = 'unexpected_finish' if finish else 'missing_finish'
                    raise InvalidResponse(f'Incomplete completion: {finish}')
                failure = 'format'
                if not _valid_text(text) or not _valid_text(_TLS.reasoning):
                    raise InvalidResponse('Expected Unicode completion text')
                decision = parse_fn(text)
                used_rf = ('none' if active_messages
                           else (caps.get('rf', default_format) if response_format == 'auto' else response_format))
                _, inline_cot = split_reasoning_wrappers(text.strip()) if isinstance(text, str) else ('', '')
                stream_cot = getattr(_TLS, 'reasoning', '') or ''
                cot_text = '\n'.join(dict.fromkeys(p for p in (stream_cot.strip(), inline_cot.strip()) if p))
                result = dict(decision=decision, text=text, prompt_hash=prompt_hash, usage=usage, finish_reason=finish,
                              request_bytes=len(body), response_format=used_rf,
                              attempts=attempts, retry_usage=retry_usage,
                              latency_ms=round((time.monotonic() - exec_start) * 1000, 2))
                if active_messages:
                    result['max_tokens'] = native_limit
                if retry_events:
                    result['retry_events'] = retry_events
                    if request_budget is not None:
                        request_budget.recovered(truncated=any(e['reason'] in TRUNCATED_FINISHES for e in retry_events),
                                                 reduced=reduction is not None)
                if reduction:
                    result['history_reduction'] = dict(reduction, prompt_hash=prompt_hash)
                    # Checkpoint reuse requires matching the full original, too.
                    layout = prompt_hash.partition(':')[0]
                    _, result['prompt_hash'] = observation(prompt, layout in ('blocks', 'desk-blocks', 'desk-gpt'),
                                                           layout == 'desk-gpt')
                if cot_text:
                    result['reasoning_text'] = cot_text
                if isinstance(stop_event, RequestCancellation) and stop_event.first_delta is not None:
                    result['first_delta_ms'] = round((stop_event.first_delta - sent) * 1000, 2)
                return result
        except InterruptedError:
            raise
        except _ProviderError as exc:
            rejected('content_filter' if _is_content_filter(exc.body) else f'http_{exc.status}')
            if exc.status == 403 and _policy_refusal(exc.body):
                # The same prompt is blocked on every route. Leave this trial incomplete.
                raise InvalidResponse('Provider policy refusal (HTTP 403)') from exc
            if model_seed is not None and exc.status in (400, 422) and 'seed' in exc.body.lower():
                raise FatalAPIError('Endpoint rejected the requested model sampling seed') from exc
            probed_messages = (active_messages and not explicit_messages
                               and host != 'api.anthropic.com' and not caps.get('messages_ok'))
            if probed_messages and exc.status in (403, 404, 405, 501) and not _is_content_filter(exc.body):
                with _LOCK:
                    shared = _CAPS.setdefault(cap_key, {})
                    shared['no_messages_api'] = True
                    shared.pop('messages_api', None)
                last_caps = None
                continue
            if _is_fatal(exc.status, exc.body):
                raise FatalAPIError(str(exc)) from exc
            if (active_messages and native_limit > NATIVE_INITIAL_TOKENS and exc.status in (400, 422)
                    and 'max_tokens' in exc.body.lower()):
                raise OutputLimitError('Provider rejected increased output limit') from exc
            filtered = _is_content_filter(exc.body)
            if exc.status in (400, 422) and not filtered:
                # Negotiate only if the next wire request actually changes.
                # Merge flags learned by other workers without regressing them.
                negotiated = caps.copy()
                if _negotiate_400(negotiated, exc.body, requested_format=default_format,
                                  active_messages=active_messages):
                    if probed_messages and negotiated.get('no_reasoning'):
                        negotiated.pop('no_reasoning', None)
                        negotiated['no_messages_api'] = True
                elif probed_messages:
                    negotiated['no_messages_api'] = True
                candidate = request(negotiated, format_retries, last_fmt_reason)
                if candidate[:4] != (req_path, active_messages, headers, body):
                    with _LOCK:
                        shared = _CAPS.setdefault(cap_key, {})
                        shared.update({k: v for k, v in negotiated.items()
                                       if caps.get(k) != v and shared.get(k) == caps.get(k)})
                        if negotiated.get('no_messages_api'):
                            shared.pop('messages_api', None)
                    # Reuse this encoding unless a peer changed the shared capabilities.
                    req_path, active_messages, headers, body, prompt_hash, pkey = candidate
                    last_caps = negotiated
                    continue
            if exc.status not in RETRYABLE_STATUS and not filtered:
                raise FatalAPIError(str(exc)) from exc
            is_rl = exc.status in (429, 529)
            delay = _retry_delay(exc.retry_after, retries, rate_limited=is_rl)
            if is_rl:
                with _LOCK:
                    now_rl = time.monotonic()
                    own_until = max(_COOLDOWN.get(cap_key, 0), now_rl + delay)
                    delay = own_until - now_rl
                    _COOLDOWN[cap_key] = own_until
                    prev_slot = _PACE_UNTIL[cap_key][0] if cap_key in _PACE_UNTIL else 0.0
                    _PACE_UNTIL[cap_key] = (max(prev_slot, own_until), own_until + 12.0)
            eff_max = max(max_retries, 6) if (is_rl and max_retries > 0) else max_retries
            if retries >= eff_max:
                if filtered:
                    raise InvalidResponse('Provider content filter') from exc
                raise
            retries += 1
        except (OSError, http.client.HTTPException, InvalidResponse, json.JSONDecodeError) as exc:
            if sent is not None:
                if isinstance(exc, (OSError, http.client.HTTPException)):
                    failure = 'transport'
                rejected(failure, usage if post_ok else None)
            _remaining(deadline, stop_event)
            if retries >= max_retries:
                if isinstance(exc, json.JSONDecodeError):
                    raise InvalidResponse('Malformed provider JSON') from exc
                raise
            if isinstance(exc, ContextLimitError):
                if reduction or parse_fn is not extract_decision:
                    raise
                wire_prompt, reduction = _reduce_history(prompt)
                if not reduction:
                    raise
                last_caps = None
                delay = 0
            elif isinstance(exc, OutputLimitError):
                if max_tokens is not None or (active_messages and native_limit >= NATIVE_MAX_TOKENS):
                    raise
                if active_messages:
                    native_limit = min(native_limit * 2, NATIVE_MAX_TOKENS)
                    last_caps = None
                delay = 0
            elif failure == 'format':
                format_retries += 1
                last_fmt_reason = str(exc)
                last_caps = None
                delay = random.uniform(0.05, 0.2)
            else:
                disconnected = isinstance(exc, (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError))
                delay = 0 if disconnected and not retries else _retry_delay(None, retries)
            retries += 1
        finally:
            if lead_ev is not None:
                with _LOCK:
                    # A capability retry may already have changed pkey.
                    if _INFLIGHT_PREFIX.get(lead_key) is lead_ev:
                        del _INFLIGHT_PREFIX[lead_key]
                        if post_ok:
                            _WARMED_PREFIXES.pop(lead_key, None)
                            if len(_WARMED_PREFIXES) >= 2048:
                                del _WARMED_PREFIXES[next(iter(_WARMED_PREFIXES))]
                            _WARMED_PREFIXES[lead_key] = time.monotonic() + 300
                lead_ev.set()
            if isinstance(stop_event, RequestCancellation):
                stop_event.prefill_event = None
                stop_event.started_at = None
            if concurrency_limiter is not None:
                concurrency_limiter.release()
            if wait_ev is not None:
                waited_on = wait_ev
                _wait_for_prefill(wait_ev, deadline, stop_event)
        if delay >= _remaining(deadline, stop_event):
            raise TimeoutError('Retry would exceed the chat completion deadline')
        if request_budget is not None:
            request_budget.check()
        _sleep_interruptible(delay, stop_event)
        if own_until is not None and time.monotonic() < own_until:
            with _LOCK:
                if _COOLDOWN.get(cap_key) == own_until:
                    _COOLDOWN.pop(cap_key, None)
                    _PACE_UNTIL.pop(cap_key, None)
