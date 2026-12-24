"""Offline regression coverage for Rust key fields and self-contained edit tasks."""
from unittest.mock import patch

from offline import Offline, batch, choice, h, tool

FIELDS = ('    key: PosKey,', '            key: pos_key(&tr.pos),',
          '            let key = pos_key(pos);',
          '                    assert!(!k.to_ascii_lowercase().contains("net"), "unexpected net key: {k}");')
DIFF = choice(text='diff --git a/a.txt b/a.txt\n--- a/a.txt\n+++ b/a.txt\n'
                   '@@ -1 +1 @@\n-hello\n+updated\n')


class RustLabels(Offline):
    def test_whole_source_result_and_serialized_request(self):
        for name, lines in (('money.rs', FIELDS[:3]), ('mechanism.rs', FIELDS[3:])):
            (self.tree/name).write_text('first\n' + '\n'.join(lines) + '\n')
        reads = [batch(tool('a', path='money.rs', limit=1),
                       tool('b', path='mechanism.rs', limit=1)),
                 batch(tool('c', path='money.rs', start=2),
                       tool('d', path='mechanism.rs', start=2))]
        self.observe([*reads, DIFF], 'DONE', 3, mode='implement')
        results = self.results('a', 'b', 'c', 'd')
        self.assertTrue(all(r['ok'] for r in results))
        self.assertEqual([row['text'] for r in results[2:] for row in r['data']],
                         list(FIELDS))

    def test_assignments_and_non_matching_values_are_still_sensitive(self):
        for line in ('key: PosKey', 'key: PosKey,', '    key: PosKeyExtra,',
                     '    key: "PosKey",', '    key: pos_key("sample"),',
                     'let key = "sample";', 'let key = pos_key(pos) + "sample";',
                     '    key: pos_key(&tr.pos), sample', 'unexpected net key: sample");',
                     'unexpected net key: {k}sample");', 'api key: PosKey,',
                     'secret: PosKey,', r'    k\u0065y: sample',
                     FIELDS[2] + '\npassword = "sample"'):
            with self.subTest(line=line), self.assertRaises(h.SensitiveData):
                h.check_text(line)

    def test_secret_outside_read_window_blocks_entire_source(self):
        for secret in ('    key: "' + self.bait() + '",', self.key, 'Bearer ' + self.bait()):
            (self.tree/'sample.rs').write_text('\n'.join((*FIELDS, secret)) + '\n')
            self.observe([batch(tool('a', path='sample.rs', limit=1),
                                tool('b', path='sample.rs', start=2, limit=1))],
                         'TOOL_ERRORS', 1, mode='implement')
            self.assertEqual([(e['denied_at'], e['error'], e['denials'])
                              for e in self.events if e['event']=='tool'],
                             [('dispatch', 'DENIED', 1), ('dispatch', 'DENIED', 2)])


class VerifiedExcerpts(Offline):
    def setUp(self):
        super().setUp()
        self.args = h.parse_args(['--worktree', str(self.tree), '--mode', 'implement',
                                  '--spec', str(self.spec), '--output', 'out'])
        (self.tree/'a.txt').write_text('hello\nother\nworld\n')
        self.pack = ('<!-- verified-excerpts -->\nAllowlist: ~a.txt\nTối đa 799 dòng.\n'
                     '```text L1-L1\nhello\n```\n\n```text L3-L3\nworld\n```\n')
        self.spec.write_text(self.pack)

    def session(self, reply):
        self.posts = []
        def client(method, endpoint, key, body, timeout):
            if method=='GET':
                return {'data': [{'id': self.args.model}]}
            self.posts.append(body)
            return reply
        return h.run_session(self.args, client=client, key=self.key)

    def test_verified_ranges_supply_evidence_without_tools(self):
        self.assertTrue(self.session(DIFF).startswith('diff --git '))
        self.assertEqual(len(self.posts), 1)
        body = self.posts[0]
        self.assertNotIn('tools', body)
        self.assertNotIn('tool_choice', body)
        self.assertNotIn('bắt buộc gọi read', body['messages'][0]['content'])
        self.assertNotIn('other', body['messages'][1]['content'])

    def test_tool_call_cannot_dispatch(self):
        with patch.object(h, 'dispatch') as dispatch, self.assertRaisesRegex(h.Fail, 'LIMIT'):
            self.session(batch(tool()))
        dispatch.assert_not_called()

    def test_invalid_or_stale_excerpts_fail_before_http(self):
        for spec in (self.pack.split('```')[0], self.pack.replace('world', 'stale'),
                     self.pack.replace('L3-L3', 'L3-L4'), self.pack.replace('L1-L1', 'L0-L1'),
                     self.pack.replace('hello', ' hello'), self.pack.replace('~a.txt','~../a.txt'),
                     self.pack.replace('~a.txt','~a.txt\nAllowlist: ~b.txt')):
            self.spec.write_text(spec)
            with self.subTest(spec=spec), self.assertRaisesRegex(h.Fail, 'SPEC_INVALID'):
                h.run_session(
                    self.args, client=lambda *args: self.fail('unexpected HTTP'), key=self.key)

    def test_unquoted_lines_are_screened_too(self):
        (self.tree/'a.txt').write_text('hello\npassword = "sample"\nworld\n')
        with self.assertRaisesRegex(h.Fail, 'SPEC_INVALID'):
            h.run_session(self.args, client=lambda *args: self.fail('unexpected HTTP'), key=self.key)
