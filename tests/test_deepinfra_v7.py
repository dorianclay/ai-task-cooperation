import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openrouter_replication import openrouter_deepinfra_v7 as b
from openrouter_replication import run_deepinfra_v7 as runner


class DeepInfra(unittest.TestCase):
    def test_preflight_accepts_exact_discounted_price_boundary(self):
        from unittest.mock import MagicMock
        endpoint = {'tag': 'deepinfra/fp8', 'provider_name': 'DeepInfra', 'quantization': 'fp8',
                    'pricing': {'prompt': '0.000000098', 'completion': '0.000000294'},
                    'supported_parameters': ['tools', 'reasoning', 'response_format', 'max_tokens',
                                             'tool_choice', 'structured_outputs', 'reasoning_effort']}
        with tempfile.TemporaryDirectory() as directory:
            client = b.Client(directory, 1600, paid=True, budget=1, provider='deepinfra/fp8')
            with patch.object(b.urllib.request, 'urlopen', return_value=MagicMock()), patch.object(b.json, 'load', return_value={'data': {'endpoints': [endpoint]}}):
                client.preflight()
            self.assertEqual(client.provider, 'deepinfra/fp8')

    def test_thinking_control_and_equal_output_caps(self):
        spec = {'api_id': b.MODEL, 'paid_run': True}
        on = b.request_body(spec, '', [], [], True, None, True)
        off = b.request_body(spec, '', [], [], False, None, True)
        self.assertEqual(on['reasoning'], {'enabled': True, 'exclude': False, 'effort': 'medium'})
        self.assertEqual(off['reasoning'], {'enabled': False, 'exclude': False, 'effort': 'none'})
        self.assertEqual(on['max_tokens'], off['max_tokens'])
        self.assertEqual(off['max_tokens'], 16000)
        self.assertFalse(off['provider']['allow_fallbacks'])
        self.assertEqual(b.request_body(spec, '', [], [], False, None, False)['max_tokens'], 4000)

    def test_provider_pin_and_pre_dispatch_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                b.Client(directory, 1600, paid=True, budget=1, provider='deepinfra/fp8/flex')
            c = b.Client(directory, 1600, paid=True, budget=.01, provider='deepinfra/fp8')
            c.provider = 'deepinfra/fp8'
            c.endpoint = {'context_length': 1048576, 'pricing': {'prompt': .000000098, 'completion': .000000294}}
            body = b.request_body({'api_id': b.MODEL, 'paid_run': True}, '', [], [], False, None, True)
            with patch.object(b.urllib.request, 'urlopen') as dispatch:
                with self.assertRaisesRegex(RuntimeError, 'budget exhausted'):
                    c.complete(body, {})
                dispatch.assert_not_called()
            self.assertEqual(body['provider']['only'], ['deepinfra/fp8'])
            self.assertEqual(body['provider']['max_price'], {'prompt': .098, 'completion': .294})

    def test_validation_cannot_enter_replication(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'source'; source.mkdir()
            out = Path(directory) / 'out'; out.mkdir()
            (source / 'manifest.json').write_text(json.dumps({'identity': {'phase': 'validation'}}))
            with self.assertRaisesRegex(SystemExit, 'Different phase'):
                runner.restore(source, out, {'phase': 'replication'}, 1)

    def test_off_audit_rejects_reported_reasoning(self):
        calls = [{'conversation': 1, 'thinking_text': 'reasoning', 'tokens_reasoning': 2}]
        result = runner.audit([], calls, 2, 'off')
        self.assertIn('thinking-off response contains reasoning evidence', result['errors'])
        unknown = runner.audit([], [{'conversation': 1, 'tokens_reasoning': None}], 2, 'off')
        self.assertTrue(any('unavailable' in warning for warning in unknown['warnings']))
