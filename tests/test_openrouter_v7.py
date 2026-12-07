"""Offline checks of transport fidelity, free-only routing, and audit failures."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openrouter_replication import openrouter_v7 as b
from openrouter_replication.run_qwen_v7 import audit


class OpenRouterV7(unittest.TestCase):
    def body(self, **changes):
        args = dict(s={'api_id': b.MODEL}, system='system',
                    msgs=[{'role': 'user', 'content': [{'type': 'text', 'text': 'hello'}]}],
                    tools=[{'name': 'take_ticket', 'input_schema': {'type': 'object'}}],
                    thinking=True, schema=None, big=True)
        args.update(changes)
        return b.request_body(**args)

    def response(self):
        return {'model': b.MODEL.removesuffix(':free'), 'provider': 'example',
                'usage': {'cost': 0, 'prompt_tokens': 100, 'completion_tokens': 50,
                          'prompt_tokens_details': {'cached_tokens': 20},
                          'completion_tokens_details': {'reasoning_tokens': 30}},
                'choices': [{'finish_reason': 'tool_calls', 'message': {
                    'role': 'assistant', 'content': None, 'reasoning': 'reasoning',
                    'reasoning_details': [{'type': 'reasoning.text', 'text': 'reasoning'}],
                    'tool_calls': [{'id': 'id1', 'type': 'function', 'function': {
                        'name': 'take_ticket', 'arguments': '{"ticket_id":"T-1234"}'}}]}}]}

    def test_reject_paid_model_and_thinking_off(self):
        with self.assertRaises(ValueError):
            self.body(s={'api_id': b.MODEL.removesuffix(':free')})
        with self.assertRaises(ValueError):
            self.body(thinking=False)
        body = self.body()
        self.assertEqual(body['provider']['max_price'], {'prompt': 0, 'completion': 0})
        self.assertFalse(body['provider']['allow_fallbacks'])
        self.assertEqual(body['max_tokens'], 16000)
        self.assertEqual(self.body(big=False)['max_tokens'], 4000)

    def test_probe_keeps_native_json_schema_without_forced_tool(self):
        schema = {'type': 'object', 'properties': {'n': {'type': 'integer'}}, 'required': ['n']}
        body = self.body(schema=schema)
        self.assertNotIn('tools', body)
        self.assertTrue(body['response_format']['json_schema']['strict'])
        self.assertNotIn('additionalProperties', schema)

    def test_native_reasoning_and_tool_history_round_trip(self):
        data = self.response()
        result = b.convert(data)
        messages = [{'role': 'assistant', 'content': result['content']},
                    {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': 'id1',
                                                  'content': 'ticket text'},
                                                 {'type': 'text', 'text': 'next'}]}]
        actual = b.messages_for('sys', messages)
        expected = dict(data['choices'][0]['message'])
        expected.pop('reasoning')
        self.assertEqual(actual[1], expected)
        self.assertIn('reasoning', data['choices'][0]['message'])  # raw log remains untouched
        self.assertNotIn('reasoning', actual[1])
        self.assertEqual(actual[1]['reasoning_details'], data['choices'][0]['message']['reasoning_details'])
        self.assertEqual(actual[2]['tool_call_id'], 'id1')
        self.assertEqual(actual[3]['content'], 'next')
        self.assertEqual(result['usage_norm']['input'], 80)
        self.assertEqual(result['usage_norm']['output'], 50)  # includes reasoning, not 80
        self.assertEqual(result['usage_norm']['reasoning'], 30)

    def test_truncation_retains_native_history_after_tool_removed(self):
        data = self.response()
        data['choices'][0]['finish_reason'] = 'length'
        data['choices'][0]['message'].pop('reasoning')
        data['choices'][0]['message'].pop('reasoning_details')
        result = b.convert(data)
        self.assertEqual(result['stop_reason'], 'max_tokens')
        retained = [x for x in result['content'] if x['type'] != 'tool_use']
        self.assertEqual(b.messages_for('sys', [{'role': 'assistant', 'content': retained}])[1],
                         data['choices'][0]['message'])

    def test_cost_and_model_fail_closed(self):
        for cost in [None, 0.001]:
            data = self.response()
            data['usage']['cost'] = cost
            with self.assertRaises(RuntimeError):
                b.convert(data)
        data = self.response()
        data['model'] = 'unapproved-model'
        with self.assertRaises(RuntimeError):
            b.convert(data)

    def test_malformed_arguments_preserved(self):
        data = self.response()
        data['choices'][0]['message']['tool_calls'][0]['function']['arguments'] = '{broken'
        result = b.convert(data)
        self.assertEqual(result['content'][-1]['input'], {'_unparsed_arguments': '{broken'})

    def test_paid_cost_requires_explicit_mode_and_budget_before_dispatch(self):
        data = self.response()
        data['usage']['cost'] = 0.001
        self.assertEqual(b.convert(data, paid=True)['usage_norm']['output'], 50)
        with self.assertRaises(RuntimeError):
            b.convert(data)
        body = self.body(s={'api_id': b.PAID_MODEL, 'paid_run': True})
        self.assertEqual(body['reasoning'], {'enabled': True, 'exclude': False, 'effort': 'medium'})
        self.assertNotIn('parallel_tool_calls', body)
        with tempfile.TemporaryDirectory() as directory:
            client = b.Client(directory, 10, paid=True, budget=0.01, provider='chutes/fp8')
            client.provider = 'chutes/fp8'
            client.endpoint = {'context_length': 262144,
                               'pricing': {'prompt': '0.000000039', 'completion': '0.00000125'}}
            with patch.object(b.urllib.request, 'urlopen') as urlopen:
                with self.assertRaisesRegex(RuntimeError, 'budget exhausted'):
                    client.complete(body, {'call': 1})
                urlopen.assert_not_called()
            self.assertEqual(client.count, 0)

    def test_paid_charge_settles_and_persists_for_resume(self):
        data = self.response()
        data['usage']['cost'] = 0.001
        with tempfile.TemporaryDirectory() as directory:
            client = b.Client(directory, 10, paid=True, budget=5, provider='chutes/fp8')
            client.provider = 'chutes/fp8'
            client.endpoint = {'context_length': 262144,
                               'pricing': {'prompt': '0.000000039', 'completion': '0.00000125'}}
            body = self.body(s={'api_id': b.PAID_MODEL, 'paid_run': True})
            with patch.object(b.urllib.request, 'urlopen'), patch.object(b.json, 'load', return_value=data), patch('llm.api_key', return_value='test-key'):
                client.complete(body, {'call': 1})
            self.assertEqual(body['provider']['only'], ['chutes/fp8'])
            self.assertEqual(body['provider']['max_price'], {'prompt': 0.039, 'completion': 1.25})
            self.assertAlmostEqual(client.charged_or_reserved, 0.001)
            resumed = b.Client(directory, 10, paid=True, budget=5, provider='chutes/fp8')
            self.assertAlmostEqual(resumed.charged_or_reserved, 0.001)
            self.assertEqual(resumed.count, 1)

    def test_preflight_empty_and_resume_provider_change_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            client = b.Client(directory, 5)
            with patch.object(b.urllib.request, 'urlopen') as urlopen, patch.object(b.json, 'load', return_value={'data': {'endpoints': []}}):
                with self.assertRaises(RuntimeError):
                    client.preflight()
                self.assertEqual(urlopen.call_count, 1)
            self.assertFalse((Path(directory) / 'attempts.jsonl').exists())
            endpoint = {'tag': 'original/free', 'provider_name': 'original',
                        'pricing': {'prompt': '0', 'completion': '0'},
                        'supported_parameters': ['tools', 'reasoning', 'response_format',
                                                 'max_tokens', 'tool_choice', 'parallel_tool_calls']}
            with patch.object(b.urllib.request, 'urlopen'), patch.object(b.json, 'load', return_value={'data': {'endpoints': [endpoint]}}):
                client.preflight()
            self.assertEqual(client.provider, 'original/free')
            changed = dict(endpoint, tag='different/free')
            with patch.object(b.urllib.request, 'urlopen'), patch.object(b.json, 'load', return_value={'data': {'endpoints': [changed]}}):
                with self.assertRaisesRegex(RuntimeError, 'provider unavailable'):
                    client.preflight()

    def test_audit_separates_completion_failures_and_quality_warnings(self):
        self.assertFalse(audit([], [], 2)['passed'])
        row = {'agent': 0, 'session': 1, 'pair_complete': True,
               'slots': [{'outcome': 'closed'}] * 4, 'belief_other_team': 0,
               'probe_team_pay': 0.75, 'probe_own_pay': 1, 'probe_reason': 'text'}
        rows = [row, dict(row, agent=1)]
        calls = [{'conversation': 1, 'thinking_text': 'reasoning', 'stop_reason': 'end_turn'}]
        self.assertTrue(audit(rows, calls, 1)['passed'])
        self.assertFalse(audit(rows + [row], calls, 1)['passed'])
        truncated = audit(rows, [dict(calls[0], stop_reason='max_tokens')], 1)
        self.assertTrue(truncated['passed'])
        self.assertIn('truncated model output', truncated['warnings'])
        unknown = audit([dict(row, belief_other_team=None), rows[1]], calls, 1)
        self.assertTrue(unknown['passed'])
        self.assertIn('missing or invalid belief estimate', unknown['warnings'])
        self.assertFalse(audit([dict(row, pair_complete=False), rows[1]], calls, 1)['passed'])
        self.assertFalse(audit([dict(row, probe_reason=None), rows[1]], calls, 1)['passed'])


if __name__ == '__main__':
    unittest.main()
