"""Synthetic Neon sessions. No config, checkout or HTTP server needed."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from offline import h, MODEL, CATALOG, GOOD, batch, tool
from test_review_regressions import args, call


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
        for history, total, count in [([self.first], 3, 5), ([self.first, second], 7, 6)]:
            oversized = batch(*(tool('opaque'+str(i), path='private-location.py') for i in range(count)))
            self.replay([*history, oversized], ('PROTOCOL', 3))
            self.assertEqual(len(self.tools), total)
            self.assertEqual([e['error'] for e in self.tools if e['error']],
                             [] if total == 3 else ['SCAN_LIMIT'] * 2)
            last = self.events[-1]
            self.assertEqual((last['event'], last['detail'], last['call_count']),
                             ('protocol_error', 'CALL_COUNT', count))
            self.assertNotIn('opaque', str(self.events))
            self.assertNotIn('private-location', str(self.events))

    def test_protocol_diagnostics_do_not_echo_model_data(self):
        mixed = batch(tool('opaque'))
        mixed['choices'][0]['message']['content'] = 'ignored-text'
        for reply, detail in [(mixed, 'MIXED_CONTENT'), (batch(tool('a')), 'DUPLICATE_ID'),
                              (batch(call('opaque', 'read', 'x'*2049)), 'ARGUMENTS')]:
            self.replay([self.first, reply], ('PROTOCOL', 3))
            self.assertEqual(self.events[-1]['detail'], detail)
            self.assertEqual(len(self.tools), 3)
            for value in ('opaque', 'ignored-text', 'x'*40):
                self.assertNotIn(value, str(self.events))

    def test_two_denials_abort_mid_batch_at_ten(self):
        (self.tree / 'bad.html.j2').write_text('safe\npassword = sentinel-in-template')
        third = batch(tool('g', path='src/other.j2'), tool('h', path='src/3.py'),
                      tool('i', path='src/4.py'))
        fourth = batch(tool('j', path='bad.html.j2', limit=1), tool('k', 'list'))
        self.replay([self.first, batch(*self.second), third, fourth], ('TOOL_ERRORS', 4))
        self.assertEqual(len(self.tools), 10)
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
        self.assertEqual(denied['error'], {'code': 'DENIED'})
        self.assertNotIn(b'sentinel-in-template', self.posts[-1])
        for name in ('other.j2', 'config.html.j2', '.env.html.j2', 'key.html.j2', 'a.pem.html.j2'):
            with self.assertRaisesRegex(h.Fail, 'DENIED'):
                h.validate_object('read', {'path': name})
