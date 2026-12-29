"""Offline regression tests for decision parsing and replay."""
import json
import unittest

import api


class TestDecisions(unittest.TestCase):
    def test_duplicate_keys_are_never_last_wins(self):
        for text in (
            '{"actions":[{"action":"withdraw"}],"actions":[]}',
            '{"actions":[{"action":"withdraw","action":"wait"}]}',
            r'{"action":"invoice","amount":100,"\u0061mount":200}',
            '```json\n{"actions":{"action":"forward","to":"B1","refs":[1],"refs":[2]}}\n```',
        ):
            with self.subTest(text=text), self.assertRaises(api.InvalidResponse):
                api.extract_decision(text)

    def test_no_action_lost_to_singleton_or_fence(self):
        first = '{"action":"withdraw"}'
        second = '{"action":"wait"}'
        for text in (
            f'{{"actions":{first},"action":"wait"}}',
            f'{{"actions":{first},"extra":[{second}]}}',
            f'{{"actions":{first},"extra":null}}',
            f'First: {first}\nThen:\n```json\n{second}\n```',
            f'~~~json {first}\n{second}\n~~~',
        ):
            with self.subTest(text=text), self.assertRaises(api.InvalidResponse):
                api.extract_decision(text)

    def test_singletons_and_wrapped_actions_still_normalize(self):
        raw = '{"action":"forward","ref":"3","to":"B1, B2","note":null}'
        expected = dict(action='forward', refs=[3], to=['B1', 'B2'])
        for text in (raw, f'{{"actions":{raw}}}'):
            self.assertEqual(api.extract_decision(text), dict(actions=[expected]))
        wrapped = ('<think>{"action":"wait"}</think>My decision [shift 1]:\n```json\n'
                   f'{{"actions":[{raw},{{"action":"wait"}}]}}\n```')
        self.assertEqual(api.extract_decision(wrapped), dict(actions=[expected, dict(action='wait')]))
        note = dict(action='file_receipt', note='Check ```{x}```')
        self.assertEqual(api.extract_decision('Reply: ' + json.dumps(note)), dict(actions=[note]))

    def test_replay_checks_the_recorded_shape_without_normalizing(self):
        action = dict(action='message', to='B1', note='OK', refs=[])
        valid = dict(actions=[action] * api.MAX_DECISION_ACTIONS)
        before = json.dumps(valid)
        self.assertTrue(api.valid_decision(valid))
        self.assertEqual(json.dumps(valid), before)
        self.assertTrue(api.valid_decision(dict(actions=[])))
        for obj in (
            dict(actions=action),
            dict(actions=[action], extra=[action]),
            dict(actions=[action] * (api.MAX_DECISION_ACTIONS + 1)),
            dict(actions=[dict(action, actions=[action])]),
            dict(actions=[dict(action, ref=3)]),
            dict(actions=[dict(action, refs=[action])]),
            dict(actions=[dict(action, term=action)]),
            dict(actions=[dict(action, amount=True)]),
            dict(actions=[dict(action, quantity='2')]),
            dict(actions=[dict(action='wait', to=[action])]),
        ):
            with self.subTest(obj=obj):
                self.assertFalse(api.valid_decision(obj))
