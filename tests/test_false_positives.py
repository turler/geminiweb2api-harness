"""Files that were wrongly DENIED on 2026-12-28, next to the secrets that must stay DENIED.
Synthetic values only."""
import contextlib
import time

from offline import GOOD, Offline, batch, h, tool

HEX = 'a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6'
STRONG = 'Xk9mQ2vL8pR4zW7nB3'
DEV = 'postgresql+asyncpg://shopuser:shopuser_dev_password@localhost:55433/shop'

ALLOW = {
    'docs/a.md': [
        'keeps the `#token=...` fragment', '`{base}/reset-password#token={raw_token}` verbatim', '`#token=<raw>`; next',
        'keep `#token=` fragment', '`Set-Cookie: geo_redirected=1`;', 'with `Cookie: app_locale=vi` and `X: y`',
        'send `Authorization: Bearer <access_token>`', '(Mobile/Bearer clients).',
    ],
    'src/a.ts': [
        'document.cookie = `${LOCALE_COOKIE_NAME}=; Path=/; Max-Age=0; SameSite=Lax${secureAttr}`;',
        '/**\n * Includes `credentials: "include"` and a header.\n */', '// links such as `/reset-password#token=...` (LC-1).',
        'export const POST_LOGIN_SYNC_STORAGE_KEY = "app_post_login_sync";',
        r'const s = raw.replace(/[\u0000-\u001f\u007f]/g, "");', 'const h = `Bearer ${accessToken}`;',
    ],
    'src/a.test.tsx': [
        "'event: done\\ndata: {\"prompt_tokens\":1200,\"cached_tokens\":0,\"output_tokens\":310}'",
        'process.env.NEXT_PUBLIC_SITE_KEY = "1x00000000000000000000AA";', 'share_token: "tok-1",',
    ],
    'src/a.py': [
        '"""Defaults to private (``share_token = None``)."""', 'class PaletteTokens:\n    """One theme."""\n\n    primary: str',
        'TOKENS: dict[str, tuple[str, str]] = {\n    # element: (border, primary)\n    "kim": ("#CDD5E0", "#BDCDE4"),\n}\n',
        'LIGHT_TOKENS: dict[str, dict[str, str]] = {\n    "kim": {\n        "on_primary": "#FFFFFF",\n    },\n}\n',
        'FORBIDDEN_BIRTH_KEYS = {\n    "birth_date",\n    "name",\n}\n',
        f'URL = "{DEV}"', 'u = f"postgresql://{p.username}:{p.password}@{p.host}:{p.port}/postgres"',
        'h = {"Authorization": f"Bearer {admin_token}"}', '''h = f"Bearer {reg['access_token']}"''',
    ],
    'tests/test_a.py': ['_DB_CRED = "shopuser" + ":" + "shopuser_dev_password"'],
    'messages/vi.json': [
        '{"a": {"showPassword": "Hiện mật khẩu", "tabPassword": "Mật khẩu", "INVALID_ACCESS_TOKEN": "Phiên đã hết hạn."}}',
        '{"changePassword": {"title": "Đổi mật khẩu", "min": "Tối thiểu 8 ký tự"}}',
        '{"chargeTokens": "Ước tính tối đa khoảng {tokens} token."}'],
    'messages/en.json': ['{"showPassword": "Show password", "tabPassword": "Password", "chargeTokens": "Max ~{tokens} tokens ({left}% left)."}'],
    'docker-compose.yml': [
        'x-env: &env\n  API_TOKEN: ${API_TOKEN:-}\n', 'services:\n  a:\n    environment:\n      APP_SECRET: ${APP_SECRET:-}\n',
        'services:\n  a:\n    environment:\n      DB_PASSWORD: ${DB_PASSWORD:?DB_PASSWORD is required}\n'],
}

DENY = {
    'docs/a.md': [
        '`#token=abc123def`', '`#token={hunterdragon}`', '`#token=<hunter>`', '`#token={raw_token}hunter2`', 'password=`hunter`',
        f'`Cookie: session={HEX}`', '`Cookie: app_locale=vi; session=hunter`', '`Cookie: session=hunter`',
        'token: ... hunter2', 'password: None hunter', f'Bearer {STRONG}', 'Bearer abc', 'Bearer token hunter2',
        f'`Bearer <{STRONG}>`', 'Bearer {token}hunter2',
    ],
    'src/a.ts': [
        f'document.cookie = `session={HEX}; Path=/`;', 'document.cookie = `${NAME}=hunter2; Path=/`;',
        'document.cookie = "session=hunter; Path=/";', '// credentials: "hunter"', '// token=hunter',
        f'export const STORAGE_KEY = "{HEX}";', 'const AZURE_STORAGE_KEY = "correct_horse_staple";',
        'const API_KEY = "app_post_login";', r'const password = "\u0000hunter2";', f'const h = `Bearer {STRONG}`;',
    ],
    'src/a.test.tsx': [
        "'{\"access_token\":123456789012}'", "'{\"prompt_tokens\":12,\"access_token\":\"hunter2\"}'",
        'const SITE_KEY = "1x00000000000000000000AAhunter2";', f'share_token: "tok-{HEX}",',
    ],
    'src/a.py': [
        'TOKENS = {\n    "alice": "hunter2",\n}\n', f'TOKENS = {{\n    "kim": "#CDD5E0",\n    "b": "{HEX}",\n}}\n',
        f'TOKENS = {{\n    # {HEX}\n    "kim": "#CDD5E0",\n}}\n',
        'TOKENS = {\n    "kim": "#CDD5E0",\n} | {"b": "hunter2"}\n',
        'FORBIDDEN_BIRTH_KEYS = {"hunter2"}', 'SERVICE_KEYS = {"correct_horse"}', '"""(``share_token = hunter``)"""',
        '_DB_CRED = "shopuser" + ":" + "shopuser_dev_password"',  # Outside tests.
    ],
    'tests/test_a.py': [f'_DB_CRED = "shopuser" + ":" + "{STRONG}"', '_DB_CRED = "shopuser" + ":" + "hunter2"'],
    'messages/vi.json': [
        '{"password": "hunter2"}', '{"password": "hunter"}', f'{{"token": "{STRONG}"}}', f'{{"token": "Mã: {STRONG}"}}',
        '{"password": {"value": "hunter2"}}', '{"password": "hunter2", "password": "Mật khẩu"}', '{"password": 12345678}',
        '{"tokens": ["hunter2"]}', '{"password": "Mật khẩu", "note": "token: hunter2"}', '{"password": "correct-horse"}',
        r'{"pass\u0077ord": "hunter2"}'],
    'config/vi.json': ['{"password": "Mật khẩu"}'],
    'messages/users.json': ['{"password": "Mật khẩu"}'],
    'docker-compose.yml': [
        'x-env: &env\n  API_TOKEN: ${API_TOKEN:-hunter2}\n', 'x-env: &env\n  API_TOKEN: ${API_TOKEN:-}hunter2\n',
        'services:\n  a:\n    environment:\n      APP_SECRET: ${APP_SECRET:-hunter2}\n',
        'services:\n  a:\n    environment:\n      APP_SECRET: ${APP_SECRET:?hunter2}\n'],
}

DSN_DENY = (
    f'postgresql://shopuser:{STRONG}@localhost:5432/shop', 'postgresql://shopuser:hunter2@localhost:5432/shop',
    # A development password only counts on this machine.
    'postgresql://shopuser:shopuser_dev_password@db.shop.internal/shop',
    'postgresql://shopuser:shopuser_dev_password@localhost.evil.test/shop',
    f'postgresql://u:dev@localhost:{STRONG}@db.shop.internal/shop',
    f'postgresql://{STRONG}:{STRONG}_dev@localhost/shop',
    f'postgresql://{{user}}:{{{STRONG}}}@db/shop', 'postgresql://{user}:{password}hunter2@db/shop',
    'postgresql://${U:-u}:${DB_PASSWORD:-hunter2}@db/shop', f'https://{STRONG}:{{pw}}@example.com/x',
    f'https://{HEX}@example.com/x',
)


class FalsePositives(Offline):
    def test_allow_matrix(self):
        for path, sources in ALLOW.items():
            for text in sources:
                with self.subTest(path=path, text=text):
                    self.assertEqual(h.check_text(text, path=path), text)

    def test_deny_matrix(self):
        for path, sources in DENY.items():
            for text in sources:
                with self.subTest(path=path, text=text), self.assertRaises(h.SensitiveData):
                    h.check_text(text, path=path)

    def test_dsn_with_a_credential_stays_blocked(self):
        for dsn in DSN_DENY:
            for path in ('tests/test_a.py', 'docs/a.md', None):
                with self.subTest(dsn=dsn, path=path), self.assertRaises(h.SensitiveData) as error:
                    h.check_text(f'URL = "{dsn}"', path=path)
                self.assertEqual(error.exception.rule, 'DSN')

    def test_hostile_input_is_bounded(self):
        for path, text in (('a.md', 'token=`'*60000), ('a.md', 'Bearer {'*60000), ('a.py', 'TOKENS = {\n'*40000),
                           ('a.py', '_KEY = "a"' + ' + "a"'*80000), ('a.ts', 'document.cookie = `${a}=' + '; Secure'*50000),
                           ('messages/vi.json', '{"token": "' + 'a.'*200000 + '"}'), ('a.md', '://a:{a}@'*50000),
                           ('messages/vi.json', '{"token":'*50000), ('compose.yml', 'TOKEN: ${TOKEN:-}\n'*25000)):
            begun = time.monotonic()
            with self.subTest(path=path, text=text[:20]):
                with contextlib.suppress(h.SensitiveData):
                    h.check_text(text, path=path)
                self.assertLess(time.monotonic() - begun, 4)

    def test_paths(self):
        app = 'apps/web/src/app/[locale]/'
        for path in (app + 'page.tsx', app + 'share/[shareToken]/page.tsx', app + 'chart/[profileId]/page.tsx',
                     app + '[...rest]/page.tsx', app + '[[...slug]]/page.tsx', 'pages/[token].tsx',
                     'apps/api/app/modules/auth/router.py', 'src/components/auth/LoginForm.tsx'):
            with self.subTest(path=path):
                self.assertEqual(h.check_path(path, file=True), path)
        for path in ('app/[locale]', 'app/share/[shareToken]', 'app/modules/auth'):
            with self.subTest(path=path):
                self.assertEqual(h.check_path(path, allow_root=True), path)
        for path in ('a/[a-z]*/x.ts', 'a/[..]/x.ts', 'a/[../x].ts', 'a/[/x.ts', 'a/]x[/x.ts', 'a/[a]b/x.ts', 'a/[]/x.ts',
                     'a/[a][b]/x.ts', 'a/[secret]/x.ts', 'a/[secretToken]/x.ts', 'a/[apiKey]/x.ts', 'a/[credentials]/x.ts',
                     'a/[.env]/x.ts', 'a/[.ssh]/x.ts', 'a/[id].json', 'a/[locale]/../x.ts', 'a/[locale]/.env',
                     # Only source code is readable below auth, never stored sessions.
                     'app/auth/session.json', 'app/auth/users.txt', 'app/auth/keys.py', 'app/auth/.env', 'app/auth/x/state.json',
                     'app/auth/credentials.py', 'app/.auth/router.py', 'app/auth.json', 'app/Auth_/a.py', '.ssh/a.py',
                     'app/tokens/a.py', 'app/secrets/a.py'):
            with self.subTest(path=path), self.assertRaises(h.Fail) as error:
                h.check_path(path, file=True)
            self.assertEqual((error.exception.code, error.exception.reason), ('DENIED', 'PATH_POLICY'))


class Egress(Offline):
    """Whole sessions: Offline.observe also asserts that no bait reaches a request, log or output."""
    def write(self, path, text):
        file = self.tree/path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)

    def test_read_list_grep(self):
        page, router = 'app/[locale]/share/[shareToken]/page.tsx', 'app/modules/auth/router.py'
        files = {page: 'export const marker = 1;\n', router: f'marker = 1\nURL = "{DEV}"\n',
                 'docs/a.md': 'marker `#token={raw_token}` x\n', 'messages/vi.json': '{"marker": "x",\n "tabPassword": "Mật khẩu"}\n'}
        for path, text in files.items():
            self.write(path, text)
        self.write('app/modules/auth/state.json', '{"marker": 1}\n')
        self.observe([batch(*(tool(str(i), path=p) for i, p in enumerate(files))),
                      batch(tool('l', 'list', path='app/[locale]/share'), tool('m', 'list', path='app/modules'),
                            tool('n', 'list', path='app/modules/auth'), tool('g', 'grep', query='marker')), GOOD], 'DONE', 3)
        *reads, share, modules, auth, grep = self.results('0', '1', '2', '3', 'l', 'm', 'n', 'g')
        for result, text in zip(reads, files.values()):
            self.assertTrue(result['ok'], result)
            self.assertEqual([x['text'] for x in result['data']], text.splitlines())
        self.assertEqual([x['path'] for x in share['data']], ['app/[locale]/share/[shareToken]'])
        self.assertEqual([x['path'] for x in modules['data']], ['app/modules/auth'])
        self.assertEqual([x['path'] for x in auth['data']], [router])
        self.assertEqual({x['path'] for x in grep['data']}, set(files))

    def test_real_secrets_in_the_same_places_never_leave(self):
        for path, template in (('docs/a.md', '`#token=%s`\n'), ('messages/vi.json', '{"tabPassword": "%s"}\n'),
                               ('app/modules/auth/router.py', 'URL = "postgresql://shop:%s@localhost/shop"\n'),
                               ('app/[locale]/page.tsx', 'const h = "Bearer %s";\n'),
                               ('docker-compose.yml', 'x-env: &env\n  API_TOKEN: ${API_TOKEN:-%s}\n')):
            self.write(path, template % self.bait())
            with self.subTest(path=path):
                self.observe([batch(tool('a', path=path), tool('g', 'grep', query='a'), tool('c')), GOOD], 'DONE', 2)
                read, grep, _ = self.results('a', 'g', 'c')
                self.assertEqual(read['error']['code'], 'DENIED')
                self.assertNotIn(path, {x['path'] for x in grep['data']})
