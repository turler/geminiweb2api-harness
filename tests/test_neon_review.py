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

    def test_hardened_secret_gate_pass_pwd_dockerfile_compose_lockfile(self):
        bait = self.bait()
        # 1. DB_PASS / *_PASS / *_PWD / *_KEY / SECRET_KEY in generic files
        for sample in (
            f'DB_PASS={bait}',
            f'MYSQL_PWD={bait}',
            f'REDIS_PASS: {bait}',
            f'smtp_pwd = "{bait}"',
            f'dbPass: "{bait}"',
            f'dbpass={bait}',
            f'SECRET_KEY={bait}',
            f'JWT_KEY={bait}',
            f'APP_KEY={bait}',
        ):
            with self.subTest(sample=sample):
                (self.tree / 'vars.sh').write_text('PORT=3000\n' + sample + '\n')
                res = self.query('read', path='vars.sh', start=1, limit=1)
                self.assertEqual(res['error'], {'code': 'DENIED', 'reason': 'CONTENT_POLICY', 'retryable': False})

        # 2. Dockerfile ENV / ARG: clean readable, bait blocked
        clean_df = (
            'FROM node:20-alpine\n'
            'ARG NODE_ENV=production\n'
            'ARG DB_PASS\n'
            'ARG API_TOKEN=\n'
            'ENV PORT 3000\n'
            'ENV API_TOKEN=""\n'
            'ENV SECRET_KEY=${SECRET_KEY}\n'
            'RUN npm ci\n'
        )
        (self.tree / 'Dockerfile').write_text(clean_df)
        res = self.query('read', path='Dockerfile')
        self.assertTrue(res['ok'], res)
        self.assertEqual([r['text'] for r in res['data']], clean_df.splitlines())

        for bad_df in (
            f'FROM node:20\nENV APP_TOKEN {bait}\n',
            f'FROM node:20\nENV DB_PASS "{bait}"\n',
            f'FROM node:20\nENV FOO=bar DB_PASS={bait}\n',
            f'FROM node:20\nENV \\\n  APP_TOKEN \\\n  {bait}\n',
            f'FROM node:20\nARG DB_PASS={bait}\n',
            f'FROM node:20\nARG API_TOKEN=${{API_TOKEN:-{bait}}}\n',
            f'FROM node:20\nenv app_token {bait}\n',
        ):
            with self.subTest(bad_df=bad_df):
                (self.tree / 'Dockerfile').write_text(bad_df)
                res = self.query('read', path='Dockerfile', start=1, limit=1)
                self.assertEqual(res['error'], {'code': 'DENIED', 'reason': 'CONTENT_POLICY', 'retryable': False})

        # 3. Compose environment / build.args / secrets: clean readable, bait blocked
        clean_compose = (
            'services:\n'
            '  web:\n'
            '    build:\n'
            '      context: .\n'
            '      args:\n'
            '        NODE_ENV: production\n'
            '        API_TOKEN: ${API_TOKEN}\n'
            '    environment:\n'
            '      - NODE_ENV=production\n'
            '      - API_TOKEN=${API_TOKEN}\n'
            '      - DB_PASS=\n'
            '      - REDIS_PWD\n'
            '    secrets:\n'
            '      - db_password\n'
            'secrets:\n'
            '  db_password:\n'
            '    external: true\n'
        )
        (self.tree / 'compose.yaml').write_text(clean_compose)
        res = self.query('read', path='compose.yaml')
        self.assertTrue(res['ok'], res)
        self.assertEqual([r['text'] for r in res['data']], clean_compose.splitlines())

        for bad_compose in (
            f'services:\n  web:\n    environment:\n      DB_PASS: {bait}\n',
            f'services:\n  web:\n    environment:\n      - DB_PASS={bait}\n',
            f'services:\n  web:\n    environment:\n      API_TOKEN: ${{API_TOKEN:-{bait}}}\n',
            f'services:\n  web:\n    environment:\n      PRIVATE_KEY: |\n        {bait}\n',
            f'services:\n  web:\n    build:\n      args:\n        DB_PASS: {bait}\n',
            f'services:\n  web:\n    build:\n      args:\n        - REDIS_PWD={bait}\n',
            f'services:\n  web:\n    environment: {{ DB_PASS: "{bait}" }}\n',
            f'secrets:\n  db_password:\n    value: {bait}\n',
        ):
            with self.subTest(bad_compose=bad_compose):
                (self.tree / 'compose.yaml').write_text(bad_compose)
                res = self.query('read', path='compose.yaml', start=1, limit=1)
                self.assertEqual(res['error'], {'code': 'DENIED', 'reason': 'CONTENT_POLICY', 'retryable': False})

        # 4. Lockfile URL credentials & registry auth fields
        clean_lock = (
            '{\n'
            '  "name": "web",\n'
            '  "lockfileVersion": 3,\n'
            '  "packages": {\n'
            '    "": {\n'
            '      "dependencies": {\n'
            '        "cookie": "^0.6.0",\n'
            '        "js-tokens": "^4.0.0"\n'
            '      }\n'
            '    },\n'
            '    "node_modules/cookie": {\n'
            '      "version": "0.6.0",\n'
            '      "resolved": "https://registry.npmjs.org/cookie/-/cookie-0.6.0.tgz",\n'
            '      "integrity": "sha512-abcdef"\n'
            '    }\n'
            '  }\n'
            '}\n'
        )
        (self.tree / 'package-lock.json').write_text(clean_lock)
        res = self.query('read', path='package-lock.json')
        self.assertTrue(res['ok'], res)

        for bad_lock in (
            clean_lock.replace('https://registry.npmjs.org', f'https://user:{bait}@registry.npmjs.org'),
            clean_lock.replace('https://registry.npmjs.org', f'https://{bait}@registry.npmjs.org'),
            clean_lock.replace('cookie-0.6.0.tgz', f'cookie-0.6.0.tgz?token={bait}'),
            clean_lock.replace('"integrity": "sha512-abcdef"', f'"_authToken": "{bait}"'),
            clean_lock.replace('"cookie": "^0.6.0"', f'"cookie": "{bait}"'),
            clean_lock.replace('"integrity": "sha512-abcdef"', f'"integrity": "npm_{bait[:24]}"'),
        ):
            with self.subTest(bad_lock=bad_lock[:120]):
                (self.tree / 'package-lock.json').write_text(bad_lock)
                res = self.query('read', path='package-lock.json', start=1, limit=2)
                self.assertEqual(res['error'], {'code': 'DENIED', 'reason': 'CONTENT_POLICY', 'retryable': False})

    def test_env_example_and_dockerfile_variants(self):
        bait = self.bait()
        # Clean .env.example is listed, readable, greppable; comments are redacted and empty normalized.
        clean_env = (
            '# Internal setup note\n'
            'API_TOKEN=\n'
            'API_SECRET=""\n'
            'DB_PASS=\'\'\n'
            'JWT_KEY=${JWT_KEY}\n'
            'PROFILE_LIMIT=5\n'
            'NODE_ENV=development\n'
            'NEXT_PUBLIC_APP_URL=http://localhost:3000\n'
        )
        (self.tree / '.env.example').write_text(clean_env)
        listed = [e['path'] for e in self.query('list')['data']]
        self.assertIn('.env.example', listed)
        read = self.query('read', path='.env.example')
        self.assertTrue(read['ok'], read)
        lines = [r['text'] for r in read['data']]
        self.assertEqual(lines, [
            '#',
            'API_TOKEN=""',
            'API_SECRET=""',
            'DB_PASS=""',
            'JWT_KEY=${JWT_KEY}',
            'PROFILE_LIMIT=5',
            'NODE_ENV=development',
            'NEXT_PUBLIC_APP_URL=http://localhost:3000',
        ])
        self.assertNotIn('Internal setup note', '\n'.join(lines))
        grep_hit = self.query('grep', path='.env.example', query='PROFILE_LIMIT')
        self.assertEqual(grep_hit['data'][0]['line'], 6)
        grep_comment = self.query('grep', path='.env.example', query='Internal setup')
        self.assertEqual(grep_comment['data'], [])

        # Bait / fallback / DSN / unknown syntax in .env.example blocks the ENTIRE file.
        for bad_env in (
            f'PROFILE_LIMIT=5\nAPI_TOKEN={bait}\n',
            f'PROFILE_LIMIT=5\nDB_PASS={bait}\n',
            f'PROFILE_LIMIT=5\nDB_PASS=postgres\n',
            f'PROFILE_LIMIT=5\nAPI_TOKEN=${{API_TOKEN:-{bait}}}\n',
            f'PROFILE_LIMIT=5\nDATABASE_URL=postgres://user:{bait}@db:5432/app\n',
            f'PROFILE_LIMIT=5\nSOME_VAR={bait}\n',
            f'PROFILE_LIMIT=5\n# leaked {bait}\n',
            'PROFILE_LIMIT=5\nMULTI="line1\\\nline2"\n',
            'PROFILE_LIMIT=5\nCMD=$(whoami)\n',
        ):
            with self.subTest(bad_env=bad_env):
                (self.tree / '.env.example').write_text(bad_env)
                res = self.query('read', path='.env.example', start=1, limit=1)
                self.assertEqual(res['error'], {'code': 'DENIED', 'reason': 'CONTENT_POLICY', 'retryable': False})

        # Dockerfile.dev and Dockerfile.prod clean + bait
        for df_name in ('Dockerfile.dev', 'Dockerfile.prod'):
            (self.tree / df_name).write_text('FROM node:20-alpine\nARG NODE_ENV=production\nENV PORT 3000\n')
            res = self.query('read', path=df_name)
            self.assertTrue(res['ok'], res)
            (self.tree / df_name).write_text(f'FROM node:20-alpine\nENV APP_TOKEN {bait}\n')
            res = self.query('read', path=df_name, start=1, limit=1)
            self.assertEqual(res['error'], {'code': 'DENIED', 'reason': 'CONTENT_POLICY', 'retryable': False})

        # Verify --debug-raw also never leaks bait when a bad response occurs alongside a denied file.
        (self.tree / '.env.example').write_text(f'DB_PASS={bait}\n')
        self.observe([batch(tool(), tool('b', path='.env.example')), GOOD], 'DONE', 2, flags=['--debug-raw'])
        self.assertEqual(self.results('a', 'b')[1]['error']['reason'], 'CONTENT_POLICY')
