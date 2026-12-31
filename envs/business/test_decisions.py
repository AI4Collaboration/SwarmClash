"""Offline regression tests for decision parsing and replay."""
import io
import json
import unittest
from unittest.mock import patch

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

    def test_outer_fences_and_reasoning_tags_leave_literal_note_text_intact(self):
        note = ('İ交付🙂\n"quoted" ```json\n{"x":1}\n``` ~~~data~~~ </think> </thinking> ' * 1000) + '[END]'
        obj = dict(actions=[dict(action='message', to='B1', note=note)])
        raw = api._dumps(obj)
        for text in (raw, 'Reply: ' + raw, f'```json\n{raw}\n```', f'~~~json {raw}~~~',
                     f'<think>İ</think>\n{raw}', f'<thinking>plan</thinking>\n{raw}',
                     f'<thought>step</thought>\n{raw}', f'prefill</thinking>\n{raw}',
                     f'<|begin_of_box|>{raw}<|end_of_box|>'):
            with self.subTest(prefix=text[:16]):
                self.assertEqual(api.extract_decision(text), obj)
                self.assertNotIn('[END]', api.split_reasoning_wrappers(text)[1])
        with self.assertRaises(api.InvalidResponse):
            api.extract_decision('```json\n' + raw)

    def test_reasoning_extraction_covers_provider_shapes_and_deduplicates(self):
        class Stream(io.BytesIO):
            fp = None

            def isclosed(self):
                return self.tell() == len(self.getvalue())

        self.assertEqual(api._extract_reasoning_piece(dict(
            reasoning='same', reasoning_details=[dict(type='reasoning.text', text='same')],
        )), 'same')
        self.assertEqual(api._extract_reasoning_piece(dict(
            reasoning=None, reasoning_details=[
                dict(type='reasoning.summary', summary='sum '),
                dict(type='reasoning.encrypted', data='secret'),
                dict(type='reasoning.text', text='tail'),
            ],
        )), 'sum tail')
        self.assertEqual(api._extract_reasoning_piece(dict(
            thinking_blocks=[dict(type='redacted_thinking', data='x'), dict(type='thinking', thinking='blk')],
        )), 'blk')
        self.assertEqual(api._extract_reasoning_piece(dict(
            reasoning=dict(summary=[dict(type='summary_text', text='nested')]),
        )), 'nested')
        frames = [
            dict(choices=[dict(delta=dict(content=[dict(type='thinking', thinking='step 1 '),
                                                   dict(type='text', text='{"actions":')]))]),
            dict(choices=[dict(delta=dict(thinking_blocks=[dict(type='thinking', thinking='step 2')],
                                          content='[]}'), finish_reason='stop')]),
        ]
        raw = ''.join('data: ' + json.dumps(f) + '\n\n' for f in frames) + 'data: [DONE]\n\n'
        api._TLS.reasoning = ''
        text, _, finish, _ = api._read_sse(Stream(raw.encode()), idle_timeout=5, deadline=float('inf'))
        self.assertEqual((text, finish, api._TLS.reasoning), ('{"actions":[]}', 'stop', 'step 1 step 2'))

        def dup_post(*_args):
            api._TLS.reasoning = 'same thought'
            return '<think>same thought</think>\n{"actions":[]}', {}, 'stop', None

        with patch.object(api, '_post', side_effect=dup_post):
            res = api.invoke_chat_completion(model='test', instructions='', prompt={})
        self.assertEqual(res['reasoning_text'], 'same thought')

        # A gateway can negotiate away display, but not an explicit effort.
        api.reset_runtime_caches()
        cl_reqs = []

        def cl_post(_ep, path, _headers, body, *_args):
            payload = json.loads(body)
            cl_reqs.append((path, payload))
            if len(cl_reqs) == 1:
                raise api._ProviderError(422, 'Unknown field: thinking.display')
            if len(cl_reqs) == 2:
                raise api._ProviderError(400, 'Unknown parameter: output_config')
            api._TLS.reasoning = 'summarized cot'
            return '{"actions":[]}', {'prompt_tokens': 50, 'completion_tokens': 10}, 'stop', None

        with patch.object(api, '_post', side_effect=cl_post):
            cl_res = api.invoke_chat_completion(
                model='claude-opus-5-6', instructions='sys', prompt={'actor': 'A1'},
                effort='high', base_url='https://gateway.example.test/v1', api_key='k',
            )
        self.assertEqual(cl_res['reasoning_text'], 'summarized cot')
        self.assertEqual(cl_reqs[0][1]['thinking'], {'type': 'adaptive', 'display': 'summarized'})
        self.assertEqual(cl_reqs[0][1]['output_config'], {'effort': 'high'})
        self.assertEqual(cl_reqs[1][1]['thinking'], {'type': 'adaptive'})
        self.assertEqual(cl_reqs[1][1]['output_config'], {'effort': 'high'})
        self.assertEqual(cl_reqs[2][0], '/v1/chat/completions')
        self.assertEqual(cl_reqs[2][1]['reasoning_effort'], 'high')

        # A native endpoint has no alternate route: never record a default-effort
        # generation as a low-effort observation.
        error = api._ProviderError(400, 'Unknown parameter: output_config.effort')
        with patch.object(api, '_post', side_effect=error) as post, self.assertRaisesRegex(api.FatalAPIError, 'effort'):
            api.invoke_chat_completion(model='claude-opus-5-6', instructions='sys', prompt={},
                                       effort='low', base_url='https://api.anthropic.com/v1')
        self.assertEqual(post.call_count, 1)

        # Unverified /v1/messages gateway 403/501/400 falls back cleanly to /v1/chat/completions.
        api.reset_runtime_caches()
        fb_reqs = []

        def fb_post(_ep, path, _headers, body, *_args):
            fb_reqs.append((path, json.loads(body)))
            if path.endswith('/messages'):
                raise api._ProviderError(403, 'Route /v1/messages not allowed for OpenAI key')
            return '{"actions":[]}', {'prompt_tokens': 40, 'completion_tokens': 8}, 'stop', None

        with patch.object(api, '_post', side_effect=fb_post):
            api.invoke_chat_completion(
                model='claude-sonnet-5-6', instructions='sys', prompt={'actor': 'A1'},
                effort='high', base_url='https://openai-proxy.example.test/v1', api_key='k',
            )
        self.assertEqual([r[0] for r in fb_reqs], ['/v1/messages', '/v1/chat/completions'])
        self.assertEqual(fb_reqs[1][1]['reasoning_effort'], 'high')

    def test_bad_unicode_cannot_reach_a_checkpoint_or_turn_into_replacement_text(self):
        class Stream(io.BytesIO):
            fp = None

            def isclosed(self):
                return self.tell() == len(self.getvalue())

        with self.assertRaisesRegex(api.InvalidResponse, 'UTF-8'):
            api._read_sse(Stream(b'data: {"choices":[{"delta":{"content":"x\xffy"}}]}\n'),
                          idle_timeout=10, deadline=float('inf'))
        bad = r'{"actions":[{"action":"message","to":"B1","note":"broken \ud800"}]}'
        self.assertFalse(api.valid_decision(json.loads(bad)))
        with self.assertRaises(api.InvalidResponse):
            api.extract_decision(bad)
        replies = [(bad, {}, 'stop', None), ('{"actions":[]}', {}, 'stop', None)]
        with patch.object(api, '_post', side_effect=replies), patch.object(api, '_sleep_interruptible'):
            result = api.invoke_chat_completion(model='test', instructions='', prompt={}, max_retries=1)
        self.assertEqual(result['attempts'], 2)
        self.assertEqual(result['decision'], {'actions': []})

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
