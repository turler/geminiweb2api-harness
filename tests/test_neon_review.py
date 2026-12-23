"""Neon's second §8.1 review. Only synthetic credentials and mock HTTP."""
import signal
from unittest.mock import patch

from offline import Offline, h, tool, batch, GOOD


class NeonReview(Offline):
    def query(self, name, **args):
        self.observe([batch(tool(), tool('b', name, **args)), GOOD], 'DONE', 2)
        return self.results('a', 'b')[1]

    def bridge_key(self):
        self.key = 'BRIDGE-9f8e7d6c5b4a3210-SENTINEL'
        # The old clips exposed only 15 bytes, invisible to a full-key check.
        self.baits.append(self.key[:15])

    def test_grep_clip(self):
        self.bridge_key()
        (self.tree / 'docs').mkdir()
        line = 'needle' + 'a' * 279 + self.key
        self.assertEqual(line[285:300], self.key[:15])
        (self.tree / 'docs/notes.md').write_text(line)
        result = self.query('grep', query='needle')
        self.assertTrue(result['partial'])
        self.assertEqual(result['data'], [])

    def test_log_clip(self):
        self.bridge_key()
        self.commit('a' * 145 + self.key)
        result = self.query('git_log')
        self.assertEqual(result['data'][0]['subject'], '[filtered]')

    def test_log_oid_before_abbreviation(self):
        self.commit()
        ref = (self.tree / '.git/HEAD').read_text().strip().removeprefix('ref: ')
        self.key = (self.tree / '.git' / ref).read_text().strip()
        self.baits.append(self.key[:12])
        self.observe([batch(tool('a', 'git_log'))], 'SENSITIVE_DATA', 1)

    def test_read_outside_page(self):
        self.bridge_key()
        (self.tree / 'app.py').write_text('ordinary\n' * 199 + self.key)
        result = self.query('read', path='app.py', start=1, limit=50)
        self.assertEqual(result['error']['code'], 'DENIED')

    def test_diff_sources_before_selection(self):
        self.bridge_key()
        path = self.tree / 'app.py'
        def content(first, last):
            return first + '\n' + 'ordinary\n' * 199 + last + '\n'
        def check_both():
            for staged in (False, True):
                if staged:
                    self.git('add', path.name)
                result = self.query('git_diff', path=path.name, staged=staged, limit=4)
                self.assertEqual(result['error']['code'], 'DENIED')
        path.write_text(content('old', self.key))
        self.commit()
        path.write_text(content('new', 'clean'))
        check_both()
        self.git('commit', '-qm', 'clean')
        path.write_text(content('newer', self.key))
        status = self.query('git_status')
        self.assertTrue(status['partial'])
        self.assertEqual(status['data'], [])
        check_both()

    def test_fallbacks_and_concatenation(self):
        self.commit()
        self.baits.append('SENTINEL_')
        for value in ('api_key = os.getenv("API_KEY", "SENTINEL_HARDCODED_SECRET")',
                      'password = os.environ["DB_PASS"] or "SENTINEL_DB_PASS"',
                      'token = process.env.TOKEN || "SENTINEL_TOKEN"',
                      'secret: ${APP_SECRET:-SENTINEL_YAML_SECRET}',
                      'secret: ${APP_VALUE:-SENTINEL_YAML_SECRET}',
                      'password = "" + "SENTINEL_CONCAT_PASS"',
                      "password = '' 'SENTINEL_ADJACENT'",
                      'api_keys = [] + ["SENTINEL_LIST"]'):
            with self.subTest(value=value):
                name = 'app.yaml' if value.startswith('secret:') else 'config.py'
                path = self.tree / name
                path.write_text('needle\n' + value)
                self.observe([batch(tool(), tool('r', path=name),
                                    tool('g', 'grep', path=name, query='needle')), GOOD], 'DONE', 2)
                _, read, grep = self.results('a', 'r', 'g')
                self.assertEqual(read['error']['code'], 'DENIED')
                self.assertEqual(grep['data'], [])
                self.assertTrue(grep['partial'])
                self.assertEqual(self.query('git_diff', path=name)['error']['code'], 'DENIED')

    def test_label_filter_before_serialization(self):
        for value in ('api_key = os.getenv("API_KEY", "SENTINEL")', 'password = "" + "SENTINEL"',
                      'password = """,SENTINEL"""', r'password = "\"',
                      'secret: ${APP_VALUE:-SENTINEL}', 'token = process.env.TOKEN + "SENTINEL"',
                      'password = os.environ["PASS"] or "SENTINEL"'):
            with self.subTest(value=value), self.assertRaisesRegex(h.Fail, 'SENSITIVE_DATA'):
                h.check_text(value)

    def test_pure_references_and_empty_values(self):
        values = ['api_key = os.getenv("API_KEY")', "password = os.environ['DB_PASS'] # local",
                  'token = process.env.TOKEN // local', 'secret: ${APP_SECRET}',
                  'password = ""', "token = ''", '{"api_keys": [], "other": 1}']
        for value in values:
            self.assertEqual(h.check_text(value), value)
        (self.tree / 'config.py').write_text('\n'.join(values))
        result = self.query('read', path='config.py')
        self.assertEqual([row['text'] for row in result['data']], values)

    def test_basic_and_key_labels(self):
        self.baits.extend(['SENTINEL_KEY', 'dXNlcjpzZW50aW5lbA=='])
        for value in ('Authorization: Basic dXNlcjpzZW50aW5lbA==', 'Authorization: Basic YTpi',
                      'private_key = "SENTINEL_KEY"', 'access_key = "SENTINEL_KEY"',
                      'signing_key = "SENTINEL_KEY"', 'ACCESS-KEY: SENTINEL_KEY',
                      '{"signingKeys": ["SENTINEL_KEY"]}'):
            with self.subTest(value=value):
                (self.tree / 'app.py').write_text(value)
                self.assertEqual(self.query('read', path='app.py')['error']['code'], 'DENIED')

    def test_joined_names_never_opened(self):
        for name in ('mysecret.txt', 'htpasswd.txt', 'db_creds.txt', 'dbcreds.txt',
                     'mytoken.txt', 'appcredentials.txt', 'prodaccesskey.txt', 'mySeCrEt.txt'):
            path = self.tree / name
            path.write_text(self.bait())
            self.forbidden.add(path)
            with self.subTest(name=name):
                self.assertEqual(self.query('read', path=name)['error']['code'], 'DENIED')
                self.assertNotIn(name, self.attempts)
        self.assertEqual(self.query('list')['data'], [{'path': 'a.txt', 'kind': 'file'}])
        self.assertEqual(self.query('grep', query='M')['data'], [])

    def test_socket_and_alarm_order(self):
        def socket_first():
            raise TimeoutError()
        def alarm_first():
            signal.raise_signal(signal.SIGALRM)
            self.fail('alarm did not abort the request')
        for failure in (socket_first, alarm_first):
            for method in ('GET', 'POST'):
                with self.subTest(first=failure.__name__, method=method), patch.object(h.time, 'sleep') as sleep:
                    if method == 'GET':
                        rc = self.observe([], 'TIMEOUT', 0, catalog=[failure])
                    else:
                        rc = self.observe([failure], 'TIMEOUT', 1)
                    self.assertEqual(rc, 4)
                    sleep.assert_not_called()
                    event = [e for e in self.events if e['event'] == 'http'][-1]
                    self.assertEqual((event['method'], event['error'], event['sent']), (method, 'TIMEOUT', True))
                    self.assertEqual(self.events[-1]['retries'], 0)

    def test_connect_cap_and_deadline(self):
        for timeout, code, rc in ((10, 'CONNECT_FAILED', 3), (4, 'TIMEOUT', 4)):
            with self.subTest(timeout=timeout), patch.object(h.http.client, 'HTTPConnection') as factory:
                conn = factory.return_value
                conn.connect.side_effect = TimeoutError()
                with self.assertRaises(h.Fail) as caught:
                    h.request_json('GET', '/v1/models', self.key, timeout=timeout)
                self.assertEqual((caught.exception.code, caught.exception.exit_code), (code, rc))
                conn.request.assert_not_called()
                conn.close.assert_called_once()
