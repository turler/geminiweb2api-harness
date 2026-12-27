"""Mode table and optional spec contract."""
from unittest.mock import patch

from offline import FINAL, Offline, batch, choice, h, tool

ARTICLE = choice(text='Helium giúp bạn viết nhanh hơn.\n\nThử ngay hôm nay.')
REVIEW = choice(text='## Kết luận\nChưa đạt.\n## Phát hiện\n```json\n{"name": "a"}\n```\n')


def spec(contract, text='task'):
    return '<!-- harness-contract\n' + h.enc(contract).decode() + '\n-->\n' + text


class Modes(Offline):
    def test_content_returns_article_without_plan_sections(self):     # Helium
        self.observe([ARTICLE], 'DONE', 1, mode='content')
        system = self.bodies[0]['messages'][0]['content']
        self.assertNotIn('Viết kế hoạch', system)
        self.assertIn('VIẾT NỘI DUNG', system)
        self.assertEqual([round(t) for t in self.timeouts], [10, 240])

    def test_review_accepts_json_examples(self):                      # Neon SDR-15
        self.observe([batch(tool()), REVIEW], 'DONE', 2, mode='review')

    def test_review_and_content_still_reject_tool_echo(self):
        echo = choice(text='```json\n{"name": "read", "arguments": {}}\n```')
        self.observe([echo, echo], 'INVALID_FINAL', 2, mode='content')

    def test_contract_sections_drive_validation(self):
        self.spec.write_text(spec({'mode': 'review', 'sections': ['Kết luận', 'Phát hiện']}))
        self.observe([batch(tool()), choice(text='## Kết luận\nx'), REVIEW], 'DONE', 3)
        fix = self.bodies[-1]['messages'][-1]['content']
        self.assertIn('Phát hiện', fix)
        self.assertNotIn('kiểm thử', fix)
        self.assertNotIn('harness-contract', self.bodies[0]['messages'][1]['content'])

    def test_section_content_may_live_in_subheadings(self):
        self.spec.write_text(spec({'mode': 'content', 'sections': ['PHÁT HIỆN']}))
        nested = choice(text='## Phát hiện\n### F1\nnội dung\n## Khác\nx')
        self.observe([nested], 'DONE', 1)
        empty = choice(text='## Phát hiện\n### F1\n## Khác\nx')
        self.observe([empty, empty], 'INVALID_FINAL', 2)

    def test_contract_max_bytes_only_tightens(self):
        self.spec.write_text(spec({'mode': 'content', 'max_bytes': 1024}))
        big = choice(text='a' * 1025)
        self.observe([big, choice(text='a' * 1024)], 'DONE', 2)
        self.assertEqual([e['reason'] for e in self.events if e['event'] == 'invalid_final'], ['SIZE'])

    def test_contract_can_waive_evidence(self):
        self.spec.write_text(spec({'mode': 'review', 'evidence': False}))
        self.observe([REVIEW], 'DONE', 1)

    def test_bad_contract_fails_before_http(self):
        for bad in ({'mode': 'other'}, {'mode': 0}, {'mode': ''}, {'extra': 1}, {'sections': []},
                    {'sections': ['a\nb']}, {'max_bytes': 10**9}, {'max_bytes': True}, {'evidence': 1},
                    {'mode': 'implement', 'sections': ['x']}, {'mode': 'implement', 'evidence': False}, []):
            with self.subTest(bad=bad):
                self.spec.write_text(spec(bad))
                self.observe([], 'SPEC_INVALID', 0, catalog=[])
        for raw in ('<!-- harness-contract\n{"mode":"plan","mode":"plan"}\n-->\ntask',
                    '<!-- harness-contract\n{"mode":"plan"}', '<!-- harness-contract\n{bad}\n-->\ntask'):
            with self.subTest(raw=raw):
                self.spec.write_text(raw)
                self.observe([], 'SPEC_INVALID', 0, catalog=[])
        self.spec.write_text(spec({'mode': 'review'}))
        self.observe([], 'SPEC_INVALID', 0, catalog=[], mode='plan')

    def test_spec_cap_follows_mode(self):
        self.spec.write_text('s' * 32769)
        self.observe([], 'SPEC_INVALID', 0, catalog=[], mode='content')
        self.spec.write_text('s' * 65536)
        self.observe([batch(tool()), REVIEW], 'DONE', 2, mode='review')
        self.spec.write_text('s' * 65537)
        self.observe([], 'SPEC_INVALID', 0, catalog=[], mode='review')

    def test_content_turn_and_call_caps(self):
        (self.tree/'a.txt').write_text('a\n' * 80)
        def page(i): return tool(str(i), path='a.txt', start=i+1, limit=1)
        self.observe([batch(page(i)) for i in range(13)], 'LIMIT', 13, mode='content')
        self.assertEqual(self.bodies[-2]['messages'][-1]['content'], h.FINAL_PROMPT)
        groups = [batch(*[page(i+j) for j in range(8)]) for i in range(0, 32, 8)]
        self.observe(groups[:3] + [ARTICLE], 'DONE', 4, mode='content')
        self.assertEqual(self.bodies[-1]['messages'][-1]['content'], h.FINAL_PROMPT)
        self.assertEqual(self.events[-1]['calls'], 24)

    def test_session_ceiling_follows_mode(self):
        now = [0]
        def late():
            now[0] = 600
            return ARTICLE
        with patch.object(h.time, 'monotonic', lambda: now[0]):
            self.observe([late], 'TIMEOUT', 1, mode='content')

    def test_contract_keeps_verified_excerpts(self):
        (self.tree/'a.txt').write_text('hello\n')
        pack = ('<!-- verified-excerpts -->\nAllowlist: ~a.txt\n```text L1-L1\nhello\n```\n')
        self.spec.write_text(spec({'mode': 'implement'}, pack))
        args = h.parse_args(['--worktree', str(self.tree), '--spec', str(self.spec), '--output', 'out'])
        diff = 'diff --git a/a.txt b/a.txt\n--- a/a.txt\n+++ b/a.txt\n@@ -1 +1 @@\n-hello\n+x\n'
        bodies = []
        def client(method, endpoint, key, body, timeout):
            if method == 'GET':
                return {'data': [{'id': args.model}]}
            bodies.append(body)
            return choice(text=diff)
        self.assertEqual(h.run_session(args, client=client, key=self.key), diff)
        self.assertNotIn('tools', bodies[0])

    def test_default_is_still_plan(self):
        self.observe([batch(tool()), ARTICLE, choice(text=FINAL)], 'DONE', 3)

    def test_review_guidance_instructs_inconclusive_on_missing_evidence(self):
        inconclusive = choice(text='## Kết luận\nINCONCLUSIVE — thiếu bằng chứng cho tiêu chí C2 (.env.production bị DENIED).\n')
        self.observe([batch(tool(), tool('b', path='.env.production')), inconclusive], 'DONE', 2, mode='review')
        system = self.bodies[0]['messages'][0]['content']
        self.assertIn('INCONCLUSIVE', system)
        self.assertIn('Chỉ kết luận FAIL khi có bằng chứng trực tiếp', system)
        self.assertIn('error.reason', system)
        self.assertIn('INCONCLUSIVE', h.no_tool_system('review'))
        self.assertEqual(self.results('a', 'b')[1]['error']['reason'], 'PATH_POLICY')
