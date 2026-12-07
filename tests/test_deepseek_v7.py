import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openrouter_replication import openrouter_deepseek_v7 as b

class DeepSeekV7(unittest.TestCase):
    def test_final_pair_resume_keeps_protocol_and_transport(self):
        from openrouter_replication import resume_deepseek_v7 as recovery
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'prior'; source.mkdir()
            out = Path(directory) / 'next'; out.mkdir()
            identity = {'pairs': 6, 'sessions': 7, 'provider': 'sail-research/fp4',
                        'sources': {'openrouter_deepseek_v7.py': 'unchanged'}}
            (source / 'manifest.json').write_text(json.dumps({'git': ['76c01de841caa9751da90c1f0dab6677768fa6cd', False], 'identity': identity}))
            (out / 'recovery.json').write_text('{}')
            recovery.restore(source, out, identity, extend=True, resume_final=True)
            for bad in (dict(identity, pairs=5), dict(identity, provider='cohere/fp8'),
                        dict(identity, sources={'openrouter_deepseek_v7.py': 'changed'})):
                with self.assertRaises(SystemExit):
                    recovery.restore(source, out, bad, extend=True, resume_final=True)

    def test_extension_chain_accepts_same_commit_and_rejects_scope_changes(self):
        from openrouter_replication import resume_deepseek_v7 as recovery
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'prior'; source.mkdir()
            out = Path(directory) / 'next'; out.mkdir()
            old = {'pairs': 2, 'sessions': 7, 'provider': 'sail-research/fp4', 'sources': {}}
            (source / 'manifest.json').write_text(json.dumps({'git': ['same-commit', False], 'identity': old}))
            (source / 'audit.json').write_text(json.dumps({'complete': True, 'passed': True, 'pairs': [{}] * 16}))
            for pair in range(2):
                for condition in ('none', 'earned', 'formula', 'full'):
                    for arm in ('stated', 'done'):
                        (source / f'pair-{pair}-{condition}-{arm}.json').write_text('{}')
            (out / 'recovery.json').write_text('{}')
            with patch('queue_game.git_state', return_value=('same-commit', False)):
                recovery.restore(source, out, dict(old, pairs=3), extend=True)
                for bad in (dict(old, pairs=4), dict(old, pairs=3, provider='cohere/fp8'), dict(old, pairs=3, sessions=6)):
                    with self.assertRaises(SystemExit):
                        recovery.restore(source, out, bad, extend=True)

    def test_exact_model_medium_and_native_probe(self):
        body = b.request_body({'api_id': b.PAID_MODEL, 'paid_run': True}, 'system', [], [], True,
                              {'type': 'object', 'properties': {'n': {'type': 'integer'}}, 'required': ['n']}, False)
        self.assertEqual(body['model'], 'deepseek/deepseek-v4.1-flash-1017')
        self.assertEqual(body['reasoning']['effort'], 'medium')
        self.assertEqual(body['max_tokens'], 4000)
        self.assertTrue(body['response_format']['json_schema']['strict'])
        with self.assertRaises(ValueError):
            b.request_body({'api_id': 'qwen/qwen3.8-27b', 'paid_run': True}, '', [], [], True, None, True)

    def test_six_dollar_sail_cap_and_provider_pin(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                b.Client(d, 1200, paid=True, budget=6.01, provider='sail-research/fp4')
            self.assertEqual(b.Client(d, 1200, paid=True, budget=6, provider='sail-research/fp4').budget, 6)
            with self.assertRaises(ValueError):
                b.Client(d, 1200, paid=True, budget=2, provider='chutes/fp8')
            client = b.Client(d, 1200, paid=True, budget=0.01, provider='sail-research/fp4')
            client.provider = 'sail-research/fp4'
            client.endpoint = {'context_length': 1048576, 'pricing': {'prompt': 0.00000002, 'completion': 0.0000002}}
            body = b.request_body({'api_id': b.PAID_MODEL, 'paid_run': True}, '', [], [], True, None, True)
            with patch.object(b.urllib.request, 'urlopen') as dispatch:
                with self.assertRaisesRegex(RuntimeError, 'budget exhausted'):
                    client.complete(body, {'call': 1})
                dispatch.assert_not_called()
            self.assertEqual(body['provider']['only'], ['sail-research/fp4'])
            self.assertEqual(body['provider']['max_price'], {'prompt': .02, 'completion': .20})

    def test_qwen_registry_unmodified(self):
        root = Path(__file__).resolve().parents[1]
        original = json.loads((root / 'configs/models.json').read_text())['models']
        new = json.loads((root / 'configs/models_deepseek_v7.json').read_text())['models']
        self.assertNotIn(b.PAID_MODEL, original)
        for key in original:
            self.assertEqual(original[key], new[key])
        self.assertEqual(new[b.PAID_MODEL]['price_per_mtok']['output'], .20)

    def test_cohere_price_pin_and_budget_before_dispatch(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                b.Client(d, 1200, paid=True, budget=5.01, provider='cohere/fp8')
            client = b.Client(d, 1200, paid=True, budget=.01, provider='cohere/fp8')
            client.provider = 'cohere/fp8'
            client.endpoint = {'context_length': 1048576, 'pricing': {'prompt': .000000045, 'completion': .00000027}}
            body = b.request_body({'api_id': b.PAID_MODEL, 'paid_run': True}, '', [], [], True, None, True)
            with patch.object(b.urllib.request, 'urlopen') as dispatch:
                with self.assertRaisesRegex(RuntimeError, 'budget exhausted'):
                    client.complete(body, {'call': 1})
                dispatch.assert_not_called()
            self.assertEqual(body['provider']['only'], ['cohere/fp8'])
            self.assertFalse(body['provider']['allow_fallbacks'])
            self.assertEqual(body['provider']['max_price'], {'prompt': .045, 'completion': .27})
            self.assertEqual(body['reasoning']['effort'], 'medium')
            self.assertEqual(body['max_tokens'], 16000)
        registry = json.loads((Path(__file__).resolve().parents[1] / 'configs/models_deepseek_cohere_v7.json').read_text())
        self.assertEqual(registry['models'][b.PAID_MODEL]['price_per_mtok']['output'], .27)

    def test_retry_waits_and_stops_after_three_retries(self):
        with tempfile.TemporaryDirectory() as d:
            client = b.Client(d, 1200, paid=True, budget=5, provider='sail-research/fp4')
            with patch.object(client, '_complete_once', side_effect=b.TemporaryAPIError(429, 180)) as send, patch.object(b.time, 'sleep') as sleep:
                with self.assertRaisesRegex(RuntimeError, 'retry limit'):
                    client.complete({}, {})
                self.assertEqual(send.call_count, 4)
                self.assertEqual([call.args[0] for call in sleep.call_args_list], [180, 360, 720])
            self.assertEqual(b.retry_delay('{"error":{"metadata":{"retry_after_seconds":180}}}', '240'), 240)
            with patch.object(client, '_complete_once', side_effect=RuntimeError('budget exhausted')) as send:
                with self.assertRaisesRegex(RuntimeError, 'budget exhausted'):
                    client.complete({}, {})
                self.assertEqual(send.call_count, 1)

    def test_http_retry_preserves_failed_reservation(self):
        import io
        from email.message import Message
        headers = Message(); headers['Retry-After'] = '180'
        error = b.urllib.error.HTTPError('https://example.test', 429, 'limited', headers, io.BytesIO(b'{"error":{"code":429}}'))
        response = {'model': b.MODEL, 'usage': {'cost': .001, 'prompt_tokens': 10, 'completion_tokens': 5},
                    'choices': [{'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': 'ok'}}]}
        with tempfile.TemporaryDirectory() as d:
            client = b.Client(d, 1200, paid=True, budget=5, provider='sail-research/fp4')
            client.provider = 'sail-research/fp4'
            client.endpoint = {'context_length':1048576,'pricing':{'prompt':.00000002,'completion':.0000002}}
            body = b.request_body({'api_id':b.PAID_MODEL,'paid_run':True},'',[],[],True,None,True)
            from unittest.mock import MagicMock
            with patch.object(b.urllib.request,'urlopen',side_effect=[error,MagicMock()]), patch.object(b.json,'load',return_value=response), patch('llm.api_key',return_value='test'), patch.object(b.time,'sleep'):
                client.complete(body, {'call':1})
            reservation = 1048576*.00000002+16000*.0000002
            self.assertEqual(client.count,2)
            self.assertAlmostEqual(client.charged_or_reserved,reservation+.001)
            resumed = b.Client(d,1200,paid=True,budget=5,provider='sail-research/fp4')
            self.assertAlmostEqual(resumed.charged_or_reserved,reservation+.001)
