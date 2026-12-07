"""Budget-capped OpenRouter transport. Raw records are durable before parsing."""
import contextvars
import hashlib
import json
import math
import os
from pathlib import Path
import threading
import time
import urllib.error
import urllib.request

MODEL = 'deepseek/deepseek-v4.1-flash-1017'
PAID_MODEL = MODEL
PAID_PROVIDERS = {'sail-research/fp4': {'prompt': 0.02, 'completion': 0.20},
                  'ambient/fp4': {'prompt': 0.045, 'completion': 0.25},
                  'cohere/fp8': {'prompt': 0.045, 'completion': 0.27}}
CONTEXT = contextvars.ContextVar('openrouter_context', default=None)
CLIENT = None


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    with temp.open('w', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    temp.replace(path)


def messages_for(system, messages):
    out = [{'role': 'system', 'content': system}]
    for message in messages:
        blocks = message['content']
        if message['role'] == 'assistant':
            native = next((b['_openrouter'] for b in blocks if '_openrouter' in b), None)
            if native is None:
                raise ValueError('Assistant message lacks native replay data')
            native = dict(native)
            # OpenRouter documents these as alternative representations, not two
            # separate reasoning histories. Preserve structured details once.
            if native.get('reasoning_details'):
                native.pop('reasoning', None)
                native.pop('reasoning_content', None)
            out.append(native)
        else:
            for b in blocks:
                if b['type'] == 'tool_result':
                    out.append({'role': 'tool', 'tool_call_id': b['tool_use_id'], 'content': b['content']})
                elif b['type'] == 'text':
                    out.append({'role': 'user', 'content': b['text']})
    return out


def request_body(s, system, msgs, tools, thinking, schema, big):
    paid = s['api_id'] == PAID_MODEL and s.get('paid_run') is True
    if (s['api_id'] != MODEL and not paid) or not thinking:
        raise ValueError('Only the approved model with thinking on is allowed')
    body = {'model': s['api_id'], 'messages': messages_for(system, msgs),
            'reasoning': {'enabled': True, 'exclude': False},
            'max_tokens': 16000 if big else 4000,
            'provider': {'allow_fallbacks': False, 'require_parameters': True,
                         'max_price': {'prompt': 0, 'completion': 0}}}
    if paid:
        body['reasoning']['effort'] = 'medium'
    if schema:
        body['response_format'] = {'type': 'json_schema', 'json_schema': {
            'name': 'reply', 'strict': True, 'schema': dict(schema, additionalProperties=False)}}
    elif tools:
        body['tools'] = [{'type': 'function', 'function': {
            'name': t['name'], 'description': t.get('description', ''),
            'parameters': t['input_schema']}} for t in tools]
        body['tool_choice'] = 'auto'
        # Endpoint metadata does not advertise parallel_tool_calls. The original
        # harness already rejects extra actions with its one-action-at-a-time reply.
        if not paid:
            body['parallel_tool_calls'] = False
    return body


def convert(data, paid=False):
    if 'error' in data:
        raise RuntimeError('Provider returned an error; inspect saved response')
    u = data.get('usage') or {}
    cost = u.get('cost')
    if not isinstance(cost, (int, float)) or not math.isfinite(cost) or cost < 0:
        raise RuntimeError('Invalid or missing reported cost; stopping')
    if not paid and cost != 0:
        raise RuntimeError('Nonzero or missing reported cost; stopping')
    if data.get('model') not in (MODEL, MODEL.removesuffix(':free')):
        raise RuntimeError('Unexpected returned model; stopping')
    choice = data['choices'][0]
    m = choice['message']
    reasoning = m.get('reasoning') or '\n'.join(
        d.get('text', '') for d in m.get('reasoning_details') or [] if d.get('type') == 'reasoning.text')
    blocks = []
    if reasoning:
        blocks.append({'type': 'thinking', 'thinking': reasoning})
    if m.get('content'):
        blocks.append({'type': 'text', 'text': m['content']})
    for c in m.get('tool_calls') or []:
        f = c['function']
        try:
            args = json.loads(f.get('arguments') or '{}')
            if not isinstance(args, dict):
                args = {'_unparsed_arguments': f.get('arguments')}
        except ValueError:
            args = {'_unparsed_arguments': f.get('arguments')}
        blocks.append({'type': 'tool_use', 'id': c['id'], 'name': f['name'], 'input': args})
    # Put native history on a non-tool block: the harness discards truncated tool calls.
    if not blocks or blocks[0]['type'] == 'tool_use':
        blocks.insert(0, {'type': 'text', 'text': ''})
    blocks[0]['_openrouter'] = m
    cached = (u.get('prompt_tokens_details') or {}).get('cached_tokens') or 0
    reason_tokens = (u.get('completion_tokens_details') or {}).get('reasoning_tokens')
    finish = choice.get('finish_reason')
    stop = 'max_tokens' if finish == 'length' else 'tool_use' if m.get('tool_calls') else 'end_turn'
    return {'content': blocks, 'stop_reason': stop, 'usage': u,
            'usage_norm': {'input': (u.get('prompt_tokens') or 0) - cached, 'cache_read': cached,
                           'cache_write': 0, 'output': u.get('completion_tokens') or 0,
                           'reasoning': reason_tokens, 'reasoning_exact': reason_tokens is not None}}


class TemporaryAPIError(RuntimeError):
    def __init__(self, status, retry_after=0):
        super().__init__(f'Temporary provider error {status}')
        self.status, self.retry_after = status, retry_after


def retry_delay(error_text, header=None):
    values = [header]
    try:
        meta = json.loads(error_text).get('error', {}).get('metadata', {})
        values.extend([meta.get('retry_after_seconds'), (meta.get('headers') or {}).get('Retry-After')])
    except (ValueError, AttributeError):
        pass
    delays = []
    for value in values:
        try:
            number = float(value)
            if math.isfinite(number) and number >= 0:
                delays.append(number)
        except (ValueError, TypeError):
            if isinstance(value, str):
                try:
                    from email.utils import parsedate_to_datetime
                    delays.append(max(0, parsedate_to_datetime(value).timestamp() - time.time()))
                except (ValueError, TypeError, OverflowError):
                    pass
    return max(delays, default=0)


class Client:
    def __init__(self, out, request_limit, rpm=15, paid=False, budget=0, provider=None):
        self.out = Path(out)
        self.out.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.limit, self.interval, self.last = request_limit, 60 / rpm, 0
        self.ledger = self.out / 'attempts.jsonl'
        self.count = len(self.ledger.read_text().splitlines()) if self.ledger.exists() else 0
        self.retry_not_before = 0
        self.provider = None
        self.paid, self.budget, self.requested_provider = paid, budget, provider
        ceiling = 6 if provider in ('sail-research/fp4', 'ambient/fp4') else 5
        if paid and (not 0 < budget <= ceiling or provider not in PAID_PROVIDERS):
            raise ValueError('Paid run exceeds the approved provider budget or provider allowlist')
        self.model = PAID_MODEL if paid else MODEL
        self.endpoint = None
        entries = [json.loads(s) for s in self.ledger.read_text().splitlines()] if self.ledger.exists() else []
        self.charged_or_reserved = sum(e.get('reserved', 0) for e in entries)
        self.actual_cost = 0
        for file in (self.out / 'cache').glob('*.json'):
            record = json.loads(file.read_text(encoding='utf-8'))
            cost = record.get('response', {}).get('usage', {}).get('cost')
            if isinstance(cost, (int, float)) and math.isfinite(cost) and cost >= 0:
                self.actual_cost += cost
                self.charged_or_reserved += cost - record.get('reserved', 0)

    def preflight(self):
        url = 'https://openrouter.ai/api/v1/models/' + self.model + '/endpoints'
        with urllib.request.urlopen(url, timeout=60) as r:
            data = json.load(r)
        atomic(self.out / 'endpoints.json', data)
        required = {'tools', 'reasoning', 'response_format', 'max_tokens', 'tool_choice', 'parallel_tool_calls'}
        if self.paid:
            required.remove('parallel_tool_calls')
            required.update({'structured_outputs', 'reasoning_effort'})
        good = [e for e in data['data'].get('endpoints', [])
                if (self.paid or float(e['pricing']['prompt']) == float(e['pricing']['completion']) == 0)
                and required <= set(e.get('supported_parameters', []))]
        if self.paid:
            good = [e for e in good if e.get('tag') == self.requested_provider
                    and float(e['pricing']['prompt']) <= PAID_PROVIDERS[self.requested_provider]['prompt'] / 1e6
                    and float(e['pricing']['completion']) <= PAID_PROVIDERS[self.requested_provider]['completion'] / 1e6]
        if not good:
            atomic(self.out / 'availability.json', {'available': False,
                'reason': 'No eligible endpoint advertising required reasoning, tools and structured outputs',
                'checked_at': time.time(), 'endpoint_count': len(data['data'].get('endpoints', []))})
            raise RuntimeError('No eligible endpoint advertising required reasoning, tools and structured outputs; metadata saved')
        previous = self.out / 'selected-provider.json'
        if previous.exists():
            old = json.loads(previous.read_text(encoding='utf-8'))
            selected = old.get('tag') or old['provider_name']
            good = [e for e in good if (e.get('tag') or e['provider_name']) == selected]
            if not good:
                raise RuntimeError('Previously pinned provider unavailable; refusing provider change on resume')
        endpoint = sorted(good, key=lambda e: e.get('tag') or e.get('provider_name', ''))[0]
        self.provider = endpoint.get('tag') or endpoint['provider_name']
        self.endpoint = endpoint
        atomic(self.out / 'selected-provider.json', endpoint)
        atomic(self.out / 'availability.json', {'available': True, 'provider': self.provider,
                                              'checked_at': time.time()})

    def complete(self, body, context):
        for retry in range(4):  # Initial attempt plus at most three retries.
            try:
                return self._complete_once(body, context)
            except TemporaryAPIError as error:
                delay = max(error.retry_after, 180 * 2 ** retry)
                with self.lock:
                    self.retry_not_before = max(self.retry_not_before, time.monotonic() + delay)
                if retry == 3 or delay > 900:
                    raise RuntimeError('Provider retry limit reached; progress and charges retained') from error
                print(f'Provider {error.status}: retry {retry + 1}/3 after {delay:.0f}s', flush=True)
                time.sleep(delay)

    def _complete_once(self, body, context):
        import llm
        if not self.provider:
            raise RuntimeError('Provider preflight required')
        if body['model'] != self.model:
            raise RuntimeError('Request model differs from authorized client')
        body['provider']['only'] = [self.provider]
        if self.paid:
            body['provider']['max_price'] = dict(PAID_PROVIDERS[self.requested_provider])
        key = digest({'context': context, 'body': body})
        path = self.out / 'cache' / (key + '.json')
        if path.exists():
            return convert(json.loads(path.read_text(encoding='utf-8'))['response'], paid=self.paid)
        with self.lock:
            if self.count >= self.limit:
                raise RuntimeError('Persistent API request cap reached')
            # Reserve the maximum context input plus requested output at endpoint
            # prices before dispatch. This also covers simultaneously in-flight calls.
            reserved = (self.endpoint['context_length'] * float(self.endpoint['pricing']['prompt'])
                        + body['max_tokens'] * float(self.endpoint['pricing']['completion'])) if self.paid else 0
            if self.paid and self.charged_or_reserved + reserved > self.budget:
                raise RuntimeError('API budget exhausted including in-flight reservations')
            self.charged_or_reserved += reserved
            time.sleep(max(0, self.interval - (time.monotonic() - self.last), self.retry_not_before - time.monotonic()))
            self.last = time.monotonic()
            self.count += 1
            attempt = self.count
            with self.ledger.open('a', encoding='utf-8') as f:
                f.write(json.dumps({'id': key, 'attempt': attempt, 'reserved': reserved, 'time': time.time()}) + '\n')
                f.flush()
                os.fsync(f.fileno())
        print(f'OpenRouter request {attempt}/{self.limit}', flush=True)
        req = urllib.request.Request('https://openrouter.ai/api/v1/chat/completions',
            data=json.dumps(body).encode(), headers={'Content-Type': 'application/json',
            'Authorization': 'Bearer ' + llm.api_key('openrouter')})
        record = {'context': context, 'request': body, 'reserved': reserved, 'time': time.time()}
        try:
            with urllib.request.urlopen(req, timeout=240) as r:
                record['response'] = json.load(r)
        except urllib.error.HTTPError as e:
            record.update(status=e.code, error=llm.redact(e.read().decode(errors='replace')))
            atomic(self.out / f'error-{attempt}.json', record)
            if e.code in (429, 500, 502, 503, 504):
                raise TemporaryAPIError(e.code, retry_delay(record['error'], e.headers.get('Retry-After') if e.headers else None)) from None
            raise RuntimeError(f'OpenRouter HTTP {e.code}; details saved, not retryable') from None
        except Exception as e:
            record['error'] = llm.redact(str(e))
            atomic(self.out / f'error-{attempt}.json', record)
            raise RuntimeError('OpenRouter transport failed; details saved') from None
        provider_error = record['response'].get('error')
        if provider_error:
            atomic(self.out / f'error-{attempt}.json', record)
            if provider_error.get('code') in (429, 500, 502, 503, 504):
                raise TemporaryAPIError(provider_error['code'], retry_delay(json.dumps(record['response'])))
            raise RuntimeError('Provider returned a non-retryable error; record saved')
        atomic(path, record)
        cost = record['response'].get('usage', {}).get('cost')
        if isinstance(cost, (int, float)) and math.isfinite(cost) and cost >= 0:
            with self.lock:
                self.actual_cost += cost
                self.charged_or_reserved += cost - reserved
                atomic(self.out / 'spend.json', {'actual_reported_cost': self.actual_cost,
                    'charged_or_reserved': self.charged_or_reserved, 'budget': self.budget,
                    'requests': self.count, 'provider': self.provider})
            if self.paid and cost > reserved:
                raise RuntimeError('Reported charge exceeds maximum reservation; stopping')
        return convert(record['response'], paid=self.paid)


def generate(s, system, msgs, tools, thinking, schema, big):
    if CLIENT is None:
        raise RuntimeError('Use run_deepseek_v7.py to initialize the bounded, logged backend')
    return CLIENT.complete(request_body(s, system, msgs, tools, thinking, schema, big), CONTEXT.get())
