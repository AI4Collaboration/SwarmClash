"""OpenRouter transport for a single pinned, zero-price text endpoint."""
import http.client
import json
import os
import re
from decimal import Decimal, InvalidOperation


class RouteError(RuntimeError):
    """Stop rather than switching providers or silently using a paid route."""


def _request(path, payload=None):
    key = os.environ.get('OPENROUTER_API_KEY', '').strip()
    if not key:
        raise RouteError('Set OPENROUTER_API_KEY to run a live trial')
    conn = http.client.HTTPSConnection('openrouter.ai', timeout=180)
    try:
        headers = {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'}
        body = json.dumps(payload).encode() if payload is not None else None
        conn.request('POST' if body else 'GET', '/api/v1/' + path, body=body, headers=headers)
        with conn.getresponse() as response:
            if response.status != 200:
                raise RouteError(f'OpenRouter HTTP {response.status}')
            data = json.load(response)
            if data.get('error'):
                raise RouteError('OpenRouter returned a provider error')
            return data
    finally:
        conn.close()


def _zero(value):
    try:
        return Decimal(str(value)) == 0
    except InvalidOperation:
        return False


def _free(prices):
    return (isinstance(prices, dict) and {'prompt', 'completion'} <= prices.keys()
            and all(_zero(v) for v in prices.values()))


def quote(model, tag):
    """Require zero in the account catalog and on the exact endpoint before inference."""
    if not re.fullmatch(r'[\w.-]+/[\w.:-]+', model):
        raise RouteError('Expected a concrete model ID')
    models = _request('models/user')['data']
    if not any(m['id'] == model and _free(m.get('pricing')) for m in models):
        raise RouteError('No zero-price listing for this model in the account catalog')
    info = _request(f'models/{model}/endpoints')['data']
    for ep in info['endpoints']:
        if (info['id'] == model and ep.get('tag') == tag and _free(ep.get('pricing'))
                and {'reasoning', 'response_format'} <= set(ep.get('supported_parameters') or ())):
            return dict(model=model, tag=tag, provider=ep['provider_name'], pricing=ep['pricing'])
    raise RouteError('No matching free endpoint with reasoning and JSON support')


def payload(route, instructions, packet):
    if not _free(route['pricing']):
        raise RouteError('Invalid endpoint quote')
    return {
        'model': route['model'],
        'provider': {
            'only': [route['tag']], 'allow_fallbacks': False, 'require_parameters': True,
            'max_price': {'prompt': 0, 'completion': 0, 'request': 0},
        },
        'messages': [
            {'role': 'system', 'content': instructions},
            {'role': 'user', 'content': json.dumps(packet, ensure_ascii=False, separators=(',', ':'))},
        ],
        'reasoning': {'enabled': True, 'exclude': True},
        'response_format': {'type': 'json_object'},
        'stream': False,
    }


def check_response(route, model, provider, cost):
    if not _zero(cost):
        raise RouteError('Nonzero or missing reported cost')
    if model != route['model'] or provider != route['provider']:
        raise RouteError(f'Unexpected response identity: {model} / {provider}')


def request_decision(route, request):
    response = _request('chat/completions', request)
    usage = response.get('usage') or {}
    model, provider, cost = response.get('model'), response.get('provider'), usage.get('cost')
    check_response(route, model, provider, cost)
    # A zero OpenRouter charge does not establish a zero upstream BYOK bill.
    if usage.get('is_byok') and not _zero((usage.get('cost_details') or {}).get('upstream_inference_cost')):
        raise RouteError('Nonzero or missing upstream BYOK cost')
    # Do not persist raw completions, private reasoning, or arbitrary metadata.
    choice = response['choices'][0]
    message = choice['message']
    details = usage.get('completion_tokens_details') or {}
    stats = dict(model=model, provider=provider, cost=cost,
                 finish='content_filter' if message.get('refusal') else choice.get('finish_reason'),
                 native_finish_reason=choice.get('native_finish_reason'),
                 prompt=usage.get('prompt_tokens'), completion=usage.get('completion_tokens'),
                 reasoning=details.get('reasoning_tokens', usage.get('reasoning_tokens')))
    return message.get('content'), stats
