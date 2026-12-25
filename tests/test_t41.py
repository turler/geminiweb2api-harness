"""Synthetic T41 screening regression. No external checkout or service."""
from offline import GOOD, Offline, batch, choice, h, tool


def reply(line):
    return choice(text='diff --git a/sample.rs b/sample.rs\n--- a/sample.rs\n'
                       '+++ b/sample.rs\n@@ -1 +1 @@\n-// placeholder\n+' + line + '\n')


class T41(Offline):
    def test_rust_identifiers_on_third_turn(self):
        self.spec.write_text('Metadata, hash, report_pre_net. Tối đa 799 dòng.')
        (self.tree/'contract.rs').write_text('struct Seal;\nstruct Product;\n')
        (self.tree/'receipt.rs').write_text('fn inspect(token: &str) {}\n')
        (self.tree/'sample.rs').write_text('// placeholder\n')
        reads = [batch(tool('a', path='contract.rs', limit=1), tool('b', path='receipt.rs'),
                       tool('c', path='sample.rs')), batch(tool('d', path='contract.rs', start=2))]
        line = 'fn sample(token: &str) -> bool { match token { "token" => true, _ => false } }'
        self.observe([*reads, reply(line)], 'DONE', 3, mode='implement')
        self.assertTrue(all(r['ok'] for r in self.results('a', 'b', 'c', 'd')))
        self.assertIn(line, self.plan.read_text())

    def test_concepts_and_values(self):
        for code in ('let hash = "fixture";', '["token", "secret"]',
                     'match field { Token::Net => false, _ => true }'):
            h.check_text(code)
        for code in ('token: x', 'token = "net"', 'password = "x"', 'api_key: sample',
                     'token == "sample"', 'token::sample', 'token: &str_extra',
                     '"token" => "sample",', '{"token": "sample"}', 'access_token = "sample"',
                     'fn f(token: &str) { let password = "x"; }',
                     r'{"to\u006ben": "sample"}'):
            with self.subTest(code=code), self.assertRaisesRegex(h.Fail, 'SENSITIVE_DATA'):
                h.check_text(code)

    def test_blocked_final_metadata_only(self):
        for rule, layer, data in (
            ('LABEL', 0, 'token = "' + self.bait() + '"'),
            ('LABEL', 1, r'to\u006ben = "' + self.bait() + '"'),
            ('TOKEN', 0, 'Bearer ' + self.bait()),
            ('DSN', 0, 'https://user:' + self.bait() + '@example.invalid'),
            ('SESSION_KEY', 0, self.key),
        ):
            with self.subTest(rule=rule, layer=layer):
                rc = self.observe([batch(tool()), reply(data)], 'SENSITIVE_DATA', 2, mode='implement')
                self.assertEqual(rc, 5)
                self.assertFalse(self.events[-1]['published'])
                self.assertEqual(self.tmps, [])
                event = self.events[-2]
                self.assertEqual((event['event'], event['stage'], event['rule'], event['layer']),
                                 ('sensitive_data', 'final', rule, layer))

    def test_blocked_call_before_dispatch(self):
        self.observe([batch(tool('a', 'grep', query='password=' + self.bait()))],
                     'SENSITIVE_DATA', 1, mode='implement')
        self.assertEqual(self.events[-2]['stage'], 'tool_calls')
        self.assertEqual(self.events[-1]['calls'], 0)

    def test_protocol_error_logs_shape_only(self):
        bad = batch(tool('opaque'), tool('opaque'))
        bad['choices'][0].update(index=1, finish_reason='weird-reason')
        bad['choices'][0]['message']['content'] = 'ignored-text'
        self.observe([bad, bad, bad], 'PROTOCOL', 3)
        event = self.events[-2]
        self.assertEqual({k: event[k] for k in ('finish', 'content', 'content_bytes', 'calls', 'duplicate_ids')},
                         dict(finish='other', content='str', content_bytes=12, calls=2, duplicate_ids=1))
        self.assertEqual(event['args_bytes'], len('{"path": "a.txt"}'))
        for value in ('opaque', 'weird-reason', 'ignored-text'):
            self.assertNotIn(value, str(self.events))
        self.assertFalse((self.out/'p.md.raw.json').exists())

    def test_debug_raw_keeps_first_rejected_response(self):
        self.observe([batch(tool()), choice(text='draft one'), choice(text='draft two'), GOOD],
                     'DONE', 4, flags=['--debug-raw'])
        raw = self.out/'p.md.raw.json'
        self.assertEqual(raw.stat().st_mode & 0o777, 0o600)
        self.assertEqual(h.decode(raw.read_bytes()), choice(text='draft one'))
        self.assertEqual([e['raw'] for e in self.events if e['event'] == 'raw'], ['SAVED'])

    def test_debug_raw_blocks_sensitive_response(self):
        bad = batch(tool())
        bad['choices'][0]['index'] = 1
        for secret in ('password = "' + self.bait() + '"', self.key):
            bad['choices'][0]['message']['content'] = secret
            self.observe([bad, bad, bad], 'PROTOCOL', 3, flags=['--debug-raw'])
            self.assertFalse((self.out/'p.md.raw.json').exists())
            self.assertEqual([e['raw'] for e in self.events if e['event'] == 'raw'], ['BLOCKED'])

    def test_stale_raw_file_blocks_output_name(self):
        other = self.base/'other.md'
        (self.base/'other.md.raw.json').write_text('old')
        self.observe([], 'OUTPUT_EXISTS', 0, catalog=[], pre=True, output=other)
