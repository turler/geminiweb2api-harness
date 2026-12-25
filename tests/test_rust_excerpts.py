"""Offline regression coverage for Rust key fields and self-contained edit tasks."""
from unittest.mock import patch

from offline import GOOD, Offline, batch, choice, h, tool

SIGNATURE = 'fn record_bucket(map: &mut BTreeMap<String, Bucket>, key: String, filled: bool) {'
FIELDS = ('    key: PosKey,', '            key: pos_key(&tr.pos),',
          '            let key = pos_key(pos);', SIGNATURE,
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

    def test_multiline_key_and_debug_format_through_read(self):
        lines = ("fn describe<'a>(", "    entries: &'a [meta::Entry],", "    key: &str,",
                 ") -> String {", '    format!("{} field {key:?} missing", entries.len())', "}")
        (self.tree/'input.rs').write_text('\n'.join(lines) + '\n')
        reads = [batch(tool('a', path='input.rs', limit=1),
                       tool('b', path='input.rs', start=3, limit=1)),
                 batch(tool('c', path='input.rs', start=5, limit=1))]
        diff = ('diff --git a/input.rs b/input.rs\n--- a/input.rs\n+++ b/input.rs\n'
                '@@ -3,3 +3,3 @@\n ' + lines[2] + '\n ' + lines[3] + '\n-' + lines[4] +
                '\n+    format!("missing {key:?}")\n')
        self.observe([*reads, choice(text=diff)], 'DONE', 3, mode='implement')
        self.assertEqual([r['data'][0]['text'] for r in self.results('a', 'b', 'c')],
                         [lines[0], lines[2], lines[4]])

    def test_rust_key_exceptions_do_not_hide_values(self):
        for line in ('key: &str,', 'call(    key: &str,', '    key: &str, sample',
                     '    key: &strange,', '    key: "sample",', '    api_key: &str,',
                     '{key:?}', 'format!("{key:?sample}")', 'format!("{key:sample}")',
                     'format!("{key:?}sample")', 'format!("{token:?}")',
                     'format!("{key:?} key: sample")',
                     '    key: &str,\nkey = "sample"', 'format!("{key:?}"); key = "sample"'):
            with self.subTest(line=line), self.assertRaises(h.SensitiveData) as error:
                h.check_text(line)
            self.assertEqual((error.exception.rule, error.exception.layer), ('LABEL', 0))

    def test_escaped_secret_after_debug_key_still_denies_whole_file(self):
        source = ('    key: &str,\n' + r'format!("{key:?}"); k\u0065y = "' + self.bait() + '";\n')
        with self.assertRaises(h.SensitiveData) as error:
            h.check_text(source)
        self.assertEqual((error.exception.rule, error.exception.layer), ('LABEL', 1))
        (self.tree/'sample.rs').write_text(source)
        self.observe([batch(tool('a', path='sample.rs', limit=1), tool('b')), DIFF],
                     'DONE', 2, mode='implement')
        self.assertEqual(self.results('a', 'b')[0]['error']['code'], 'DENIED')

    def test_string_key_only_in_rust_parameters(self):
        for line in (SIGNATURE, 'fn first(key: String) {}', 'fn borrowed(key: &str) {}',
                     'pub fn last(n: usize, key: &String) {}'):
            with self.subTest(line=line):
                self.assertEqual(h.check_text(line), line)

        for line in ('key: String,', 'call(key: String)', 'call(n, key: &String)',
                     'call(key: &str)', 'fn f(key: StringExtra) {}', 'fn f(token: String) {}',
                     'fn f(key: "sample") {}', 'key: "sample"', 'key = "sample"',
                     '{"key": "sample"}', 'fn f(key: String) { let key = "sample"; }'):
            with self.subTest(line=line):
                with self.assertRaises(h.SensitiveData) as error:
                    h.check_text(line)
                self.assertEqual(error.exception.rule, 'LABEL')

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
                                tool('b', path='sample.rs', start=2, limit=1)),
                          batch(tool('c')), DIFF], 'DONE', 3, mode='implement')
            self.assertEqual([(e['denied_at'], e['error'], e['denials'])
                              for e in self.events if e['event']=='tool' and e['error']],
                             [('dispatch', 'DENIED', 1), ('dispatch', 'DENIED', 1)])

    def test_key_references_pass_in_every_layer(self):
        for line in ("    key: &'a Key,", "fn f(key: &'a Key) {}", '            key: &res.blob.key,',
                     '    let key = test_key;', '        key: row.key,'):
            wrapped = h.enc({'content': h.enc({'text': line}).decode()}).decode()
            for text in (line, wrapped):
                with self.subTest(text=text):
                    h.check_text(text)

    def test_key_reference_near_misses_stay_blocked(self):
        for line in ('key: hunter2,', "key: &'a sample,", 'let key = hunter2;',
                     'let key = test_key_9f8e7d;', 'key: &res.blob.secretvalue,', 'key: abc.def.ghi,',
                     'api_key: &res.blob.key,', 'password: &res.blob.key,', "key: &'a Key = \"abc\",",
                     'let key = test_key; key = "abc"',
                     'key: a.key, # hunter2'):
            with self.subTest(line=line), self.assertRaises(h.SensitiveData):
                h.check_text(line)

    def test_split_secrets_are_joined(self):
        for text in ('AKIA\nABCDEFGH1JKLMNOP', '"sk-abc1" \n "defghijklmnop"',
                     '"ghp_abc1" + "defghijklmnop"', 'x = "AIza1" \\\n  "abcdefghijkl"',
                     '+"sk-abc1"\n+"defghijklmnop"'):
            with self.subTest(text=text), self.assertRaises(h.SensitiveData) as error:
                h.check_text(text)
            self.assertEqual(error.exception.rule, 'SPLIT')
        for text in (self.key[:9]+'\n'+self.key[9:], f'"{self.key[:9]}" + "{self.key[9:]}"'):
            with self.assertRaises(h.SensitiveData) as error:
                h.check_text(text, self.key)
            self.assertEqual(error.exception.rule, 'SESSION_KEY')
        h.check_text('task-\nadministration-guide')

    def test_key_references_survive_read_and_request_rescan(self):
        lines = ("    key: &'a Key,", '            key: &res.blob.key,', '    let key = test_key;')
        (self.tree/'audit.rs').write_text('\n'.join(lines) + '\n')
        self.observe([batch(tool('a', path='audit.rs')), GOOD], 'DONE', 2)
        self.assertEqual([row['text'] for row in self.results('a')[0]['data']], list(lines))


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
