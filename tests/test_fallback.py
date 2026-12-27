"""Packed-evidence fallback and contract-provided context."""
from unittest.mock import patch

from offline import GOOD, Offline, batch, choice, h, tool
from test_modes import REVIEW, spec

BAD = batch(tool('x'))
BAD['choices'][0]['index'] = 1


class Fallback(Offline):
    def assert_packed(self, reason):
        body = self.bodies[-1]
        self.assertNotIn('tools', body)
        self.assertNotIn('tool_choice', body)
        self.assertEqual([m['role'] for m in body['messages']], ['system', 'user', 'user'])
        self.assertIn('Không gọi tool', body['messages'][0]['content'])
        self.assertIn('hello', body['messages'][-1]['content'])
        self.assertEqual(self.events[-1]['fallback'], reason)
        self.assertEqual([e['reason'] for e in self.events if e['event'] == 'fallback'], [reason])

    def test_protocol(self):
        self.observe([batch(tool()), BAD, BAD, BAD, GOOD], 'DONE', 5)
        self.assert_packed('PROTOCOL')

    def test_http_502_is_not_resent(self):
        self.observe([batch(tool()), (502, b'x', None), GOOD], 'DONE', 3)
        self.assert_packed('HTTP_ERROR')
        self.assertNotEqual(self.raw[1], self.raw[2])

    def test_other_http_errors_stay_fatal(self):
        for status in (400, 500):
            self.observe([batch(tool()), (status, b'x', None)], 'HTTP_ERROR', 2)

    def test_tool_errors(self):
        self.observe([batch(tool(), *[tool(str(i), 'write') for i in range(5)]), GOOD], 'DONE', 2)
        self.assert_packed('TOOL_ERRORS')

    def test_turn_limit(self):
        (self.tree/'a.txt').write_text('hello\n' * 80)
        reads = [batch(tool(str(i), path='a.txt', start=i+1, limit=1)) for i in range(16)]
        self.observe([*reads, GOOD], 'DONE', 17)
        self.assert_packed('LIMIT')

    def test_nothing_to_pack(self):
        self.observe([(502, b'x', None)], 'HTTP_ERROR', 1)
        self.assertIsNone(self.events[-1]['fallback'])

    def test_only_once_and_original_error(self):
        self.observe([batch(tool()), BAD, BAD, BAD, batch(tool('z'))], 'PROTOCOL', 5)
        self.assertEqual(self.events[-1]['fallback'], 'PROTOCOL')
        self.observe([batch(tool()), (502, b'x', None), (502, b'x', None)], 'HTTP_ERROR', 3)

    def test_never_after_sensitive_data(self):
        self.observe([batch(tool()), choice(text=self.key)], 'SENSITIVE_DATA', 2)
        self.assertIsNone(self.events[-1]['fallback'])

    def test_wrong_model_is_never_packed(self):
        wrong = choice(text='x')
        wrong['model'] = h.MODELS[0]
        self.observe([batch(tool()), wrong], 'PROTOCOL', 2)

    def test_not_enough_time(self):
        (self.tree/'a.txt').write_text('a\n' * 80)
        now = [0]
        def after(seconds, reply):
            def respond():
                now[0] += seconds
                return reply
            return respond
        def page(i): return batch(tool(str(i), path='a.txt', start=i, limit=1))
        # 845 s of the 900 s session are gone when the loop breaks.
        replies = [after(110, page(1)), *[after(230, page(i)) for i in (2, 3, 4)], after(45, BAD), BAD, BAD]
        with patch.object(h.time, 'monotonic', lambda: now[0]):
            self.observe(replies, 'PROTOCOL', 7)
        self.assertIsNone(self.events[-1]['fallback'])

    def test_context_without_tools(self):
        self.spec.write_text(spec({'mode': 'review', 'tools': 'none', 'context': ['a.txt']}))
        self.observe([choice(text='ổn')], 'DONE', 1)
        body = self.bodies[0]
        self.assertNotIn('tools', body)
        self.assertIn('hello', body['messages'][-1]['content'])
        self.observe([batch(tool())], 'LIMIT', 1)
        self.assertNotIn(self.tree/'b.txt', self.paths)

    def test_context_with_tools_is_shown_up_front(self):
        self.spec.write_text(spec({'context': ['a.txt']}))
        self.observe([GOOD], 'DONE', 1)
        self.assertIn('tools', self.bodies[0])
        self.assertIn('hello', self.bodies[0]['messages'][-1]['content'])

    def test_no_tool_repair_prompt_does_not_ask_for_calls(self):
        self.spec.write_text(spec({'mode': 'content', 'tools': 'none'}))
        self.observe([BAD, choice(text='bài')], 'DONE', 2)
        self.assertNotIn('tool_calls', self.bodies[-1]['messages'][-1]['content'])

    def test_bad_context_fails_before_http(self):
        (self.tree/'s.txt').write_text('password = "' + self.bait() + '"\n')
        for name in ('s.txt', 'missing.txt', '../x.txt'):
            with self.subTest(name=name):
                self.spec.write_text(spec({'context': ['a.txt', name]}))
                self.observe([], 'SPEC_INVALID', 0, catalog=[])
                self.assertEqual([e['index'] for e in self.events if e['event'] == 'context_error'], [2])
                self.assertNotIn(name, str(self.events))
        (self.tree/'big.txt').write_text('1' * 131072)
        self.spec.write_text(spec({'context': ['big.txt']}))
        self.observe([], 'SPEC_INVALID', 0, catalog=[])
        for bad in ({'tools': 'maybe'}, {'context': []}, {'context': 'a.txt'}, {'context': ['a.txt'] * 17},
                    {'tools': 'none'}):  # plan needs evidence and nothing could supply it
            with self.subTest(bad=bad):
                self.spec.write_text(spec(bad))
                self.observe([], 'SPEC_INVALID', 0, catalog=[])

    def test_newest_evidence_wins_when_space_runs_out(self):
        self.assertEqual(h.pack_evidence(['old', 'x' * 50, 'new'], 12), ['old', 'new'])
        self.assertEqual(h.pack_evidence(['old', 'new'], 6), ['new'])
        self.assertEqual(h.pack_evidence(['pin', 'dup', 'dup', 'new'], 40, pinned=1), ['pin', 'dup', 'new'])

    def test_adaptive_partial_page_is_preserved_for_fallback(self):
        (self.tree/'articles.test.tsx').write_text(
            ''.join(f'it("case {i:03d}", () => expect({i}).toBe({i}));\n' for i in range(1, 200))
        )
        fillers=[]
        for i in range(7):
            p=self.tree/f'pad{i}.txt'
            p.write_text('p'*15300)
            fillers.append(batch(tool(f'p{i}',path=p.name)))
        self.observe([*fillers, batch(tool('art',path='articles.test.tsx',start=1,limit=200)),
                      (502, b'x', None), GOOD], 'DONE', 10)
        packed = self.bodies[-1]['messages'][-1]['content']
        self.assertIn('articles.test.tsx', packed)
        self.assertIn('case 001', packed)
        self.assertEqual(self.events[-1]['fallback'], 'HTTP_ERROR')

    def test_context_survives_a_nearly_full_body(self):
        (self.tree/'ctx.txt').write_text('CTXMARK ' + 'c'*62000)
        for i in range(4): (self.tree/f'r{i}.txt').write_text(str(i)*15300)
        self.spec.write_text(spec({'mode': 'review', 'context': ['ctx.txt']}))
        reads = [batch(tool(str(i), path=f'r{i}.txt')) for i in range(4)]
        self.observe([*reads, (502, b'x', None), REVIEW], 'DONE', 6)
        packed = self.bodies[-1]['messages'][-1]['content']
        self.assertIn('CTXMARK', packed)
        # Oldest read goes first, the rest stay in their original order.
        self.assertEqual([i for i in range(4) if f'r{i}.txt' in packed], [1, 2, 3])
        event = next(e for e in self.events if e['event'] == 'fallback')
        self.assertEqual((event['packed'], event['dropped']), (4, 1))

    def test_no_fallback_when_required_evidence_does_not_fit(self):
        self.spec.write_text('"'*54000 + 'x')
        (self.tree/'z.txt').write_text('1'*15000)
        self.observe([batch(tool('1', path='z.txt')), (502, b'x', None)], 'HTTP_ERROR', 2, mode='review')
        self.assertIsNone(self.events[-1]['fallback'])
        self.assertNotIn('fallback', [e['event'] for e in self.events])

    def test_pack_note_counts_dropped_and_denied(self):
        (self.tree/'big.txt').write_text('1'*15000)
        self.spec.write_text('"'*46000 + 'x')
        first = batch(tool('1'), tool('2', path='.env'), tool('3', path='.netrc'), tool('4', path='.env'))
        self.observe([first, batch(tool('5', path='big.txt')), batch(tool('6', path='big.txt', limit=2)),
                      (502, b'x', None), REVIEW], 'DONE', 5, mode='review')
        packed = self.bodies[-1]['messages'][-1]['content']
        event = next(e for e in self.events if e['event'] == 'fallback')
        self.assertEqual(event['dropped'], 1)
        self.assertIn('Số mục bằng chứng bị bỏ: 1. Số file DENIED: 2.', packed)
        for name in ('.env', '.netrc'): self.assertNotIn(name, packed)

    def test_banned_errors_never_fall_back(self):
        for reply, code in (((401, b'', None), 'AUTH_FAILED'), ((403, b'', None), 'AUTH_FAILED'),
                            (b'{bad', 'BAD_JSON')):
            with self.subTest(reply=reply):
                self.observe([batch(tool()), reply], code, 2)
                self.assertIsNone(self.events[-1]['fallback'])

    def test_request_scan_blocks_context_ending_in_a_label(self):
        # Passes the per-file screen: the label only gets a value once JSON quotes follow it.
        (self.tree/'label.txt').write_text('token:')
        self.spec.write_text(spec({'context': ['label.txt']}))
        self.observe([], 'SENSITIVE_DATA', 0)
