"""Synthetic Neon sessions. No config, checkout or HTTP server needed."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from offline import h, MODEL, CATALOG, GOOD, batch, tool
from test_review_regressions import args, call


# The packed fallback turn answers with a call, so the original error stands.
LATE = batch(tool('late'))


class NeonSessions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tree = Path(temp.name)
        self.root = os.open(self.tree, os.O_DIRECTORY)
        self.addCleanup(os.close, self.root)
        (self.tree / 'src').mkdir()
        for i in range(5):
            (self.tree / f'src/{i}.py').write_text(f'line {i}\n')
        # Real SCAN_LIMIT for a recursive grep from the root only.
        (self.tree / ('deep/' * 21)).mkdir(parents=True)
        self.first = batch(tool('a', 'list', path='src'), tool('b', path='src/0.py'),
                           tool('c', 'grep', path='src', query='missing'))
        self.second = [tool('d', path='src/1.py'), tool('e', path='src/2.py'),
                       tool('f', 'grep', query='missing')]

    def replay(self, replies, failure=None):
        queue = [CATALOG, *replies]
        self.posts = []
        published = []

        def client(method, endpoint, key, body, timeout):
            if method == 'POST':
                self.posts.append(h.enc(body))
            return queue.pop(0)

        with tempfile.TemporaryFile() as log:
            try:
                h.run_session(args(self.tree), client=client, key='fake-session-value', root=self.root,
                              spec_text='task', log=log, publish=published.append)
            except h.Fail as exc:
                self.assertEqual((exc.code, exc.exit_code), failure)
            else:
                self.assertIsNone(failure)
            log.seek(0)
            self.events = [json.loads(line) for line in log]
        self.assertFalse(queue)
        self.assertEqual(len(published), int(failure is None))
        self.tools = [e for e in self.events if e['event'] == 'tool']

    def test_oversized_batch_after_three_or_seven_calls(self):
        second = batch(*self.second, tool('g', 'grep', query='another'))
        for history, total in [([self.first], 3), ([self.first, second], 7)]:
            oversized = batch(*(tool('opaque'+str(i), path='private-location.py') for i in range(33)))
            self.replay([*history, oversized, oversized, oversized, LATE], ('PROTOCOL', 3))
            self.assertEqual(len(self.tools), total)
            self.assertEqual([e['error'] for e in self.tools if e['error']],
                             [] if total == 3 else ['SCAN_LIMIT'] * 2)
            last = [e for e in self.events if e['event'] == 'protocol_error'][-1]
            self.assertEqual((last['event'], last['detail'], last['call_count'], last['calls']),
                             ('protocol_error', 'CALL_COUNT', 33, 33))
            self.assertNotIn('opaque', str(self.events))
            self.assertNotIn('private-location', str(self.events))

    def test_protocol_diagnostics_do_not_echo_model_data(self):
        mixed = batch(tool('opaque'))
        mixed['choices'][0]['message']['content'] = 'ignored-text'
        for reply, note in [(mixed, 'MIXED_CONTENT'), (batch(tool('a')), 'CALL_ID'),
                            (batch(call('opaque', 'read', 'x'*4097)), 'ARGUMENTS')]:
            self.replay([self.first, reply, GOOD])
            self.assertIn([note], [e['notes'] for e in self.events if e['event'] == 'normalized'])
            for value in ('opaque', 'ignored-text', 'x'*40):
                self.assertNotIn(value, str(self.events))

    def test_two_denied_files_continue_mid_batch(self):
        (self.tree / 'bad.html.j2').write_text('safe\npassword = sentinel-in-template')
        third = batch(tool('g', path='src/other.j2'), tool('h', path='src/3.py'),
                      tool('i', path='src/4.py'))
        fourth = batch(tool('j', path='bad.html.j2', limit=1), tool('k', 'list'))
        self.replay([self.first, batch(*self.second), third, fourth, GOOD])
        self.assertEqual(len(self.tools), 11)
        self.assertEqual([(e['error'], e['denied_at'], e['denials']) for e in self.tools if e['error']],
                         [('SCAN_LIMIT', None, 0), ('DENIED', 'validation', 1), ('DENIED', 'dispatch', 2)])
        self.assertNotIn('sentinel-in-template', str(self.events))
        self.assertNotIn(b'sentinel-in-template', b''.join(self.posts))

    def test_html_template_discovery_and_publish_after_one_denial(self):
        path = 'src/template.folio.html.j2'
        (self.tree / path).write_text('hình ảnh {{ value }}')
        (self.tree / 'bad.html.j2').write_text('safe\npassword = sentinel-in-template')
        self.replay([batch(tool('a', 'list', path='src'),
                           tool('b', 'grep', path='src', query='hình ảnh'),
                           tool('c', path=path), tool('d', path='bad.html.j2', limit=1)), GOOD])
        messages = json.loads(self.posts[-1])['messages']
        self.assertIn(f'1–{h.MAX_BATCH}', messages[0]['content'])
        self.assertEqual([m['tool_call_id'] for m in messages[-4:]], list('abcd'))
        files, hits, read, denied = [json.loads(m['content']) for m in messages[-4:]]
        self.assertIn(path, [item['path'] for item in files['data']])
        self.assertEqual(hits['data'][0]['path'], path)
        self.assertEqual(read['data'][0]['text'], 'hình ảnh {{ value }}')
        self.assertEqual(denied['error'], {'code': 'DENIED', 'reason': 'CONTENT_POLICY', 'retryable': False})
        self.assertNotIn(b'sentinel-in-template', self.posts[-1])
        for name in ('other.j2', 'config.html.j2', '.env.html.j2', 'key.html.j2', 'a.pem.html.j2'):
            with self.assertRaisesRegex(h.Fail, 'DENIED'):
                h.validate_object('read', {'path': name})

    def test_denied_files_do_not_kill_session(self):
        for name in ('x.py', 'y.py'):
            (self.tree/'src'/name).write_text('password = "sentinel-value"\n')
        denied = batch(tool('d', path='src/x.py'), tool('e', path='src/y.py'))
        self.replay([self.first, denied, GOOD])          # PLAN-neon-high, high2
        self.assertEqual([e['error'] for e in self.tools[-2:]], ['DENIED']*2)
        self.assertEqual({e['denied_reason'] for e in self.tools[-2:]}, {'CONTENT_POLICY'})
        self.assertEqual({e['denied_rule'] for e in self.tools[-2:]}, {'LABEL'})
        self.assertEqual({e['denied_line'] for e in self.tools[-2:]}, {1})
        self.assertNotIn('sentinel-value', str(self.events))

    def test_denied_public_reasons_and_local_diagnostics(self):
        (self.tree / 'src/bad.foo').write_text('hello\n')
        (self.tree / 'src/big.txt').write_text('x' * 524289)
        (self.tree / 'src/leak.txt').write_text('password = "sentinel-leak"\n')
        (self.tree / 'src/nul.txt').write_bytes(b'abc\x00def')
        (self.tree / 'src/badutf8.txt').write_bytes(b'\xff\xfe')
        (self.tree / 'src/link.txt').symlink_to(self.tree / 'src/0.py')
        calls_1 = batch(
            tool('t1', path='src/bad.foo'),
            tool('t2', path='src/big.txt'),
            tool('t3', path='.env'),
            tool('t4', path='src/leak.txt'),
        )
        calls_2 = batch(
            tool('t5', path='src/link.txt'),
            tool('t6', path='src/nul.txt'),
        )
        # Keep total distinct denied files < DENIED_FILES (6) across two sessions.
        self.replay([self.first, calls_1, GOOD])
        msgs_1 = {m['tool_call_id']: json.loads(m['content'])
                  for m in json.loads(self.posts[-1])['messages'] if m['role'] == 'tool'}
        self.assertEqual(msgs_1['t1']['error'], {'code': 'DENIED', 'reason': 'UNSUPPORTED_TYPE', 'retryable': False})
        self.assertEqual(msgs_1['t2']['error'], {'code': 'DENIED', 'reason': 'FILE_TOO_LARGE', 'retryable': False})
        self.assertEqual(msgs_1['t3']['error'], {'code': 'DENIED', 'reason': 'PATH_POLICY', 'retryable': False})
        self.assertEqual(msgs_1['t4']['error'], {'code': 'DENIED', 'reason': 'CONTENT_POLICY', 'retryable': False})
        for payload in msgs_1.values():
            err = payload.get('error') or {}
            self.assertNotIn('rule', err)
            self.assertNotIn('line', err)
        self.assertNotIn(b'sentinel-leak', b''.join(self.posts))
        self.assertNotIn('sentinel-leak', str(self.events))
        self.assertNotIn(b'LABEL', b''.join(self.posts))
        self.assertEqual([(e['denied_reason'], e['denied_rule']) for e in self.tools[-4:]], [
            ('UNSUPPORTED_TYPE', 'EXTENSION'),
            ('FILE_TOO_LARGE', 'SIZE'),
            ('PATH_POLICY', 'ENV_POLICY'),
            ('CONTENT_POLICY', 'LABEL'),
        ])
        self.assertEqual(self.tools[-3]['size_bucket'], '512KiB-1MiB')
        self.assertIsInstance(self.tools[-1]['context_remaining'], int)

        self.replay([self.first, calls_2, batch(tool('t7', path='src/badutf8.txt')), GOOD])
        msgs_2 = {m['tool_call_id']: json.loads(m['content'])
                  for m in json.loads(self.posts[-1])['messages'] if m['role'] == 'tool'}
        self.assertEqual(msgs_2['t5']['error'], {'code': 'DENIED', 'reason': 'FILE_POLICY', 'retryable': False})
        self.assertEqual(msgs_2['t6']['error'], {'code': 'DENIED', 'reason': 'UNSUPPORTED_CONTENT', 'retryable': False})
        self.assertEqual(msgs_2['t7']['error'], {'code': 'DENIED', 'reason': 'UNSUPPORTED_CONTENT', 'retryable': False})
        self.assertEqual([(e['denied_reason'], e['denied_rule']) for e in self.tools[-3:]], [
            ('FILE_POLICY', 'SYMLINK'),
            ('UNSUPPORTED_CONTENT', 'NUL'),
            ('UNSUPPORTED_CONTENT', 'UTF8'),
        ])

    def test_same_denied_file_counts_once(self):
        (self.tree/'src/x.py').write_text('password = "sentinel-value"\n')
        windows = batch(tool('d', path='src/x.py', start=1), tool('e', path='src/x.py', start=2))
        self.replay([self.first, windows, GOOD])         # PLAN-neon-high5
        self.assertEqual([e['denials'] for e in self.tools[-2:]], [1, 1])

    def test_six_denied_files_stop(self):
        calls = [tool('d'+str(i), path=f'../{i}') for i in range(6)]
        self.replay([self.first, batch(*calls[:3]), batch(*calls[3:]), LATE], ('TOOL_ERRORS', 4))

    def test_hard_errors_stop_at_eight_total(self):
        bad = lambda i: tool('w'+str(i), 'write')
        good = lambda i: tool('r'+str(i), path=f'src/{i}.py')
        self.replay([batch(bad(0), bad(1), bad(2), good(0)), batch(bad(3), bad(4), bad(5), good(1)),
                     batch(bad(6), bad(7)), LATE], ('TOOL_ERRORS', 4))

    def test_large_batch_is_clipped_and_reported(self):
        (self.tree/'src/long.py').write_text('x\n'*40)
        many = [tool('m'+str(i), path='src/long.py', start=i+1, limit=1) for i in range(10)]
        self.replay([self.first, batch(*many), GOOD])
        self.assertEqual(len(self.tools), 3+8)
        self.assertIn('8/10', json.loads(self.posts[-1])['messages'][-1]['content'])

    def test_recoverable_envelopes(self):
        mixed = batch(tool('m'))
        mixed['choices'][0]['message']['content'] = 'ignored-text'
        stop = batch(tool('s', path='src/4.py'))
        stop['choices'][0]['finish_reason'] = 'stop'
        for reply, note in [(mixed, 'MIXED_CONTENT'), (batch(tool('a', path='src/3.py')), 'CALL_ID'),
                            (batch(call('n', 'read', 'x'*4097)), 'ARGUMENTS'), (stop, 'FINISH')]:
            with self.subTest(note=note):
                (self.tree/'a.txt').write_text('hello\n')
                self.replay([self.first, reply, GOOD])
                self.assertIn(note, str([e for e in self.events if e['event'] == 'normalized']))
                self.assertNotIn('ignored-text', str(self.events)+str(self.posts))

    def test_protocol_repair_is_bounded(self):
        bad = batch(*[tool('z'+str(i)) for i in range(33)])
        self.replay([self.first, bad, GOOD])
        self.replay([self.first, bad, bad, bad, LATE], ('PROTOCOL', 3))

    def test_environment_errors_do_not_count(self):
        missing = [batch(tool('m'+str(i), path=f'gone{i}.py'), tool('n'+str(i), path=f'src/{i}.py'))
                   for i in range(4)]
        missing.insert(0, batch(*[tool('q'+str(i), path=f'no{i}.py') for i in range(4)], tool('g', path='src/4.py', limit=2)))
        self.replay([*missing, GOOD])
        self.assertEqual([e['error'] for e in self.tools].count('NOT_FOUND'), 8)

    def test_neon_four_scenario_synthetic_replay(self):
        # 1. Large clean apps/web/package-lock.json (> 512 KiB)
        web = self.tree / 'apps/web'
        (web / 'config').mkdir(parents=True)
        (web / 'scripts').mkdir()
        (web / 'tests/unit').mkdir(parents=True)
        pkgs = {'': {'name': 'web', 'version': '1.0.0', 'dependencies': {'cookie': '^0.6.0'}}}
        pkgs['node_modules/cookie'] = {'version': '0.6.0', 'resolved': 'https://registry.npmjs.org/cookie/-/cookie-0.6.0.tgz'}
        for i in range(2300):
            pkgs[f'node_modules/dep-{i:04d}'] = {
                'version': '1.0.0',
                'resolved': f'https://registry.npmjs.org/dep-{i:04d}/-/dep-{i:04d}-1.0.0.tgz',
                'integrity': 'sha512-' + '0123456789abcdef' * 4,
            }
        lock_text = json.dumps({'name': 'web', 'lockfileVersion': 3, 'packages': pkgs}, indent=2) + '\n'
        self.assertGreater(len(lock_text.encode()), 524288)
        (web / 'package-lock.json').write_text(lock_text)
        # 2. Config, .env.example, Dockerfile.prod, compose.yaml + forbidden .env.production
        (web / 'config/limits.ts').write_text('export const PROFILE_LIMIT = 5;\n')
        (web / '.env.example').write_text('# note\nAPI_TOKEN=\nPROFILE_LIMIT=5\n')
        (web / '.env.production').write_text('DB_PASS=REAL-PROD-BAIT-9999\n')
        (web / 'next.config.mjs').write_text('export default { reactStrictMode: true };\n')
        (web / 'playwright.config.ts').write_text('export default { timeout: 30000 };\n')
        (web / 'Dockerfile.prod').write_text('FROM node:20-alpine\nENV NODE_ENV production\n')
        # 3. Clean .mjs/.cjs scripts
        (web / 'scripts/check.mjs').write_text('export const ok = true;\n')
        (web / 'scripts/check.cjs').write_text('module.exports = { ok: true };\n')
        # 4. Multi-line articles.test.tsx
        (web / 'tests/unit/articles.test.tsx').write_text(
            ''.join(f'test("article {i:03d}", () => expect({i}).toBe({i}));\n' for i in range(1, 120))
        )
        t1 = batch(
            tool('n1', path='apps/web/package-lock.json', start=1, limit=5),
            tool('n2', path='apps/web/config/limits.ts'),
            tool('n3', path='apps/web/.env.example'),
            tool('n4', path='apps/web/.env.production'),
        )
        t2 = batch(
            tool('n5', path='apps/web/next.config.mjs'),
            tool('n6', path='apps/web/playwright.config.ts'),
            tool('n7', path='apps/web/scripts/check.mjs'),
            tool('n8', path='apps/web/Dockerfile.prod'),
        )
        t3 = batch(
            tool('n9', path='apps/web/scripts/check.cjs'),
            tool('n10', path='apps/web/tests/unit/articles.test.tsx', start=1, limit=50),
        )
        self.replay([t1, t2, t3, GOOD])
        msgs = {m['tool_call_id']: json.loads(m['content'])
                for m in json.loads(self.posts[-1])['messages'] if m['role'] == 'tool'}
        for cid in ('n1', 'n2', 'n3', 'n5', 'n6', 'n7', 'n8', 'n9', 'n10'):
            self.assertTrue(msgs[cid]['ok'], (cid, msgs[cid]))
        self.assertEqual(msgs['n4']['error'], {'code': 'DENIED', 'reason': 'PATH_POLICY', 'retryable': False})
        self.assertNotIn(b'REAL-PROD-BAIT-9999', b''.join(self.posts))
        self.assertNotIn('REAL-PROD-BAIT-9999', str(self.events))
