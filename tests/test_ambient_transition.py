import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openrouter_replication import switch_deepseek_ambient_v7 as transition
from openrouter_replication import openrouter_deepseek_v7 as backend


class AmbientTransition(unittest.TestCase):
    def test_replay_preserves_sail_response_without_new_spend(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            (out / 'api/cache').mkdir(parents=True)
            body = {'model': backend.MODEL, 'messages': [{'role': 'user', 'content': 'original'}],
                    'provider': {'only': ['sail-research/fp4'], 'max_price': {'prompt': .02}, 'allow_fallbacks': False}}
            context = {'call': 1}
            response = {'model': backend.MODEL, 'usage': {'cost': .001}, 'choices': [{'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': 'saved'}}]}
            (out / 'api/cache/old.json').write_text(json.dumps({'request': body, 'response': response}))
            backend.atomic(out / 'transition-replay.json', {backend.digest(context):
                {'request': backend.digest(transition.normalized(body)), 'cache': 'old.json'}})
            client = Mock(); send = client.complete
            transition.guard(client, out)
            changed_route = copy.deepcopy(body)
            changed_route['provider']['only'] = ['ambient/fp4']
            changed_route['provider']['max_price'] = {'prompt': .045}
            self.assertEqual(client.complete(changed_route, context), backend.convert(response, paid=True))
            send.assert_not_called()
            changed_route['messages'][0]['content'] = 'different'
            with self.assertRaises(RuntimeError):
                client.complete(changed_route, context)
            send.assert_not_called()
            client.complete(body, {'call': 2})
            send.assert_called_once()

    def test_ambient_budget_and_price(self):
        with tempfile.TemporaryDirectory() as directory:
            backend.Client(directory, 7200, paid=True, budget=6, provider='ambient/fp4')
            with self.assertRaises(ValueError):
                backend.Client(directory, 7200, paid=True, budget=6.01, provider='ambient/fp4')
            self.assertEqual(backend.PAID_PROVIDERS['ambient/fp4'], {'prompt': .045, 'completion': .25})
