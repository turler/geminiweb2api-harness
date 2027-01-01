"""Labels in source code: types, calls and names pass, literal credentials never do.
Synthetic values only."""
import contextlib
import json
import time

from offline import FINAL, GOOD, Offline, batch, choice, h, tool

STRONG = 'Xk9$mQ2vL8pR4zW7nB3'
HEX = 'a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6'

ALLOW = {
    'src/a.ts': [
        # Types and schema builders.
        'password: string;', 'share_token: string | null;', 'token?: string', 'token: Record<string, string>;',
        'password: z.string().min(8),', 'promotionCode: z.string().optional(),',
        'password: z.string().min(8, "Password must be at least 8 characters"),',
        # Expressions and comparisons.
        'const token = await signToken(user);', 'password: hashPassword(input.password),',
        'share_token: row.share_token,', 'token: session.token,', 'const token =\n  user.token;',
        'if (token === expected) {\n  run("x")\n}', 'password == null', 'token: token as string,',
        'const token = req.headers.get("x-token");', 'const token = jwt.sign({ role: "admin" }, key);',
        'const { data } = { token, "password": body.password };',
        # Label-only strings, regexes, names and placeholders.
        r'const re = /(password|token|secret)\s*[:=]/;', 'const fields = ["password", "token", "promotionCode"];',
        'const TOKEN_COOKIE = "access_token";', 'fetch(url, { credentials: "include" });',
        'const url = `/reset?token=${token}`;', 'log("token:" + token);',
        'const q = "UPDATE users SET password = $1";', '// token: the value sent by the client',
        'password: string, // at least 8 characters',
        # The bare key label is what blocked real files containing promotionCode.
        'fields.push({ key: "promotionCode", label: "x" });', 'const key = JSON.stringify([promotionCode, kind]);',
        'useRef<{ key: string; id: string } | null>(null);',
        # Interface text.
        'password: "Mật khẩu",', 'token: "Mã xác thực",', 'password: "Enter your password",'],
    'src/a.tsx': ['<li key={promo.id}>x</li>', '<Tab key="users" title="Tab" />', '<Input password={form.password} />'],
    'src/a.py': ['items.sort(key=lambda p: p.id)', 'token: Optional[str] = None', 'token = f"{prefix}:{user.id}"',
                 'if password == expected:\n    run("x")', '"""Args:\n    token: The API token to verify.\n"""'],
    'src/a.rs': ["token: &'a str,", 'assert!(text.contains("password:"));', 'println!("token: {}", token);',
                 # Versioned types and calls after a bare key.
                 'struct Acct {\n    key: PosKeyV3,\n    fee: f64,\n}', 'key: pos_key_v3(&tr.pos),',
                 'let key = pos_key_v3(pos);', 'key: SymV12,',
                 'fn f(token: String) {}', 'let key: [u8; 32] = derive(&seed);',
                 '#[cfg(test)]\nmod t { fn a() { let token = "fake-token"; } }'],
    'src/a.go': ['token := r.Header.Get("X-Token")', 'Password: req.Password,'],
    'src/a.mjs': [
        'export const cfg = { token: process.env.API_TOKEN, password: hashPassword(input.password) };',
        'const TOKEN_COOKIE = "access_token";',
    ],
    'src/a.cjs': [
        'module.exports = { token: req.headers.get("x-token"), credentials: "include" };',
    ],
    'src/a.test.ts': ['password: "correct-horse-test"', 'promotionCode: "SALE10"', 'share_token: "test-share-token"',
                      'token: "fake-token-123"', 'password: "password123"'],
}

DENY = {
    'src/a.ts': [
        f'password = "{STRONG}"', f'secret: "{HEX}"', f'key: "{HEX}"', 'key: "hunter2"', 'const password = "hunter";',
        # Fakes are only fakes in test files.
        'password: "test-only",', 'token: "fake-token-123",', 'password: "Password1",',
        # The literal hides behind a type, a fallback, a wrapper or a line break.
        'password: string = "hunter2"', 'token: Map<string, string> = "hunter2"', 'const token = env.TOKEN || "hunter2";',
        'const token =\n  "hunter2";', 'const token = a\n  + "hunter2";', 'const token = ok ? "abc123" : "def456";',
        'password: hash("hunter2"),', 'password: { value: "hunter2" },', 'const tokens = { alice: "hunter2" };',
        'const passwords = { alice: "dragon" };',
        'token: () => "hunter2",', 'const getToken = () => { return a ?? "hunter2"; };', 'if (token === "hunter2") {',
        'const token = `${a}hunter2`;', 'password: 12345678,', 'secret: [18,52,86,120,154,188,222,240,17],',
        # Split literals.
        'const token = "abc123" + "def456789";', 'key: "hunterdragon" + "monkeyletmein",', '"token:" + "hunter2"',
        # Comments, strings and prose are not expressions.
        '// password: hunter2', '/* token: hunter */', 'const y = `\npassword: hunter\n`;', 'const y = `password: hunter',
        'const u = "/x?token=abc123";', """const s = '{"password":"hunter2"}';""", 'password: hunter two', 'password: hunter2,',
        f'password: string, // was {HEX}', f'token: a /* {HEX} */ + b,', 'X-Token: hunter', 'password: Summer2024!',
        # Escape layers.
        r'const s = "{\"password\":\"hunter2\"}";', r'p\u0061ssword: "hunter2"', r'password: "\u0068unter"',
        r'password: \u0068unter'],
    'src/a.tsx': ['<Input password="hunter2" />', '<Input password={"hunter2"} />', '<p>Password: hunter</p>'],
    'src/a.py': ['password: str = "hunter2"', '# password: hunter', 'password = """hunter2"""', 'password = rb"hunter2"',
                 'dict(password="a"\n "hunter2")', 'token = os.getenv("X", "hunter2")', '"password: {}".format("hunter2")',
                 'return"x"; password = "hunter2"', '"""\npassword: hunter\n"""'],
    'src/a.rs': ['key: hunter2,', 'let key = hunter2;', 'password: hunter_v3,', 'token: HunterV3,', 'key: "hunter_v3x9"',
                 'key: PosKeyV345,', 'key: Xk9mQ2vL8V3,', 'key: PosKeyV3::new("hunter2"),', 'key: pos_key_v3("hunter2"),',
                 'key: PosKeyV3, // was ' + HEX, '// key: hunter_v3',
                 'let token = if a { "hunter2" } else { "x" };', 'let token = r#"hunter2"#;',
                 'token: Secret { inner: "hunter2" },', 'let s = "\npassword: hunter\n";',
                 'let q = \'"\'; let password = "hunter2";', 'let token = env.unwrap_or("hunter");'],
    'src/a.go': ['token := []string{"hunter2"}', 'token := `hunter2`'],
    # A real value stays a real value in a test, whatever it is dressed as.
    'src/a.test.ts': ['password: "hunter2"', f'password: "{STRONG}"', f'token: "test-{HEX}"', 'password: "test-Xk9mQ2vL8pR4"',
                      'password: "Summer2024!"', 'token: "abc123" + "def456"'],
    'src/a.mjs': [f'export const password = "{STRONG}";', 'export const token = env.TOKEN || "hunter2";',
                  'const api_key = "hunter2";'],
    'src/a.cjs': [f'module.exports = {{ secret: "{HEX}" }};', 'const password = "hunter2";'],
    # No source rules outside source files, not even in a tests directory.
    'tests/a.json': ['{"password":"password123"}'], 'a.yaml': ['token: fake-token-123', 'password: session.token'],
    'tests/a.toml': ['password = "test"'], 'a.sh': ['PASSWORD=hunter'], 'a.md': ['password: string'],
    'a.sql': ['-- password: hunter'], 'a.html': ['password: hunter'],
}


class CodeLabels(Offline):
    def lines(self, table):
        for path, sources in table.items():
            for source in sources:
                for text in (source, 'a = 1\n' + source + '\nb = c\n'):
                    with self.subTest(path=path, text=text):
                        yield path, text

    def test_allow_matrix(self):
        for path, text in self.lines(ALLOW):
            self.assertEqual(h.check_text(text, path=path), text)

    def test_deny_matrix(self):
        for path, text in self.lines(DENY):
            with self.assertRaises(h.SensitiveData) as error:
                h.check_text(text, path=path)
            self.assertEqual(error.exception.rule, 'LABEL')

    def test_text_without_a_file_type_keeps_the_strict_rule(self):
        for text in ('password: string;', 'token: session.token,', 'const token = await signToken(user);'):
            with self.subTest(text=text), self.assertRaises(h.SensitiveData):
                h.check_text(text)

    def test_other_rules_ignore_code_context(self):
        for rule, value in (('TOKEN', 'Bearer ' + self.bait()), ('TOKEN', 'token: "ghp_ABCDEFGHIJKLMNOP"'),
                            ('TOKEN', '-----BEGIN PRIVATE KEY-----'), ('DSN', 'db://user:' + self.bait() + '@host'),
                            ('SPLIT', '"sk-abc1" + "defghijklmnop"'), ('SESSION_KEY', self.key),
                            ('SESSION_KEY', f'token = "{self.key[:9]}" + "{self.key[9:]}"')):
            with self.subTest(value=value), self.assertRaises(h.SensitiveData) as error:
                h.check_text('password: string;\n' + value, self.key, path='src/a.test.ts')
            self.assertEqual(error.exception.rule, rule)

    def test_hostile_source_is_bounded(self):
        for text in ('token = a + '*40000, 'token: ('*50000, '`${'*150000 + '\ntoken = a', '/* '*150000 + '\ntoken = a',
                     'key: "' + 'aA'*200000 + '"'):
            begun = time.monotonic()
            with contextlib.suppress(h.SensitiveData):
                h.check_text(text, path='a.ts')
            self.assertLess(time.monotonic() - begun, 4)


SOURCE = ('import { z } from "zod";\n'
          'export const Login = z.object({\n'
          '  password: z.string().min(8),\n'
          '  promotionCode: z.string().optional(),\n'
          '});\n'
          'type Share = { share_token: string | null; key: string };\n'
          'const note = "say \\"hi\\"";\n'
          'export const read = async (row: Share) => ({ token: await signToken(row.share_token) });\n')


class CodeEgress(Offline):
    def setUp(self):
        super().setUp()
        (self.tree/'src').mkdir()
        self.file = self.tree/'src/login.ts'
        self.file.write_text(SOURCE)

    def texts(self, cid, *ids):
        result = dict(zip(ids, self.results(*ids)))[cid]
        self.assertTrue(result['ok'], result)
        return [row['text'] for row in result['data']]

    def test_read_grep_and_request_rescan(self):
        first = batch(tool('a', path='src/login.ts'), tool('b', 'grep', path='src', query='password: '),
                      tool('c', path='src/login.ts', start=3, limit=1))
        self.observe([first, batch(tool('d', 'grep', query='share_token:')), GOOD], 'DONE', 3)
        ids = 'abcd'
        self.assertEqual(self.texts('a', *ids), SOURCE.splitlines())
        self.assertEqual(self.texts('b', *ids), ['  password: z.string().min(8),'])
        self.assertEqual(self.texts('c', *ids), ['  password: z.string().min(8),'])
        self.assertEqual(len(self.texts('d', *ids)), 1)

    def test_uppercase_extension_is_rescanned_the_same_way(self):
        self.file.rename(self.tree/'src/Login.TS')
        self.observe([batch(tool('a', path='src/Login.TS')), GOOD], 'DONE', 2)
        self.assertEqual(self.texts('a', 'a'), SOURCE.splitlines())

    def test_git_diff_and_status(self):
        self.commit()
        self.file.write_text(SOURCE + 'const token = session.token;\n')
        self.observe([batch(tool('a', 'git_diff', path='src/login.ts'), tool('b', 'git_status')), GOOD], 'DONE', 2)
        self.assertIn('+const token = session.token;\n', self.texts('a', 'a', 'b'))
        self.assertFalse(self.results('a', 'b')[1]['partial'])

    def test_context_and_fallback_evidence(self):
        self.spec.write_text('<!-- harness-contract\n' + json.dumps({'context': ['src/login.ts']}) + '\n-->\ntask')
        bad = choice(text=None)
        self.observe([batch(tool('a', path='src/login.ts', limit=5)), bad, bad, bad, GOOD], 'DONE', 5)
        packed = self.bodies[-1]['messages'][-1]['content']
        self.assertEqual(packed.count('promotionCode: z.string()'), 2)

    def test_finals_may_quote_source(self):
        review = FINAL + '\nXem `password: z.string().min(8)`.\n```ts\nconst token = await signToken(user);\n```\n'
        self.observe([batch(tool()), choice(text=review)], 'DONE', 2)
        diff = ('diff --git a/src/login.ts b/src/login.ts\n--- a/src/login.ts\n+++ b/src/login.ts\n'
                '@@ -3,2 +3,2 @@\n-  password: z.string().min(8),\n+  password: z.string().min(12),\n'
                '   promotionCode: z.string().optional(),\n')
        self.observe([batch(tool()), choice(text=diff)], 'DONE', 2, mode='implement')
        self.assertEqual(self.plan.read_text(), diff)

    def test_rust_diff_with_versioned_key_names(self):
        head = ('diff --git a/src/money.rs b/src/money.rs\n--- a/src/money.rs\n+++ b/src/money.rs\n'
                '@@ -1,3 +1,5 @@\n struct Acct {\n')
        diff = head + '     key: PosKeyV3,\n+    key: pos_key_v3(&tr.pos),\n+    fee: f64,\n }\n'
        self.observe([batch(tool()), choice(text=diff)], 'DONE', 2, mode='implement')
        self.assertEqual(self.plan.read_text(), diff)
        for line in (f'let key = "{self.bait()}";', f'key: pos_key_v3("{self.bait()}"),', f'// key: {self.bait()}'):
            with self.subTest(line=line):
                bad = head + f'     key: PosKeyV3,\n+    {line}\n+    fee: f64,\n }}\n'
                self.observe([batch(tool()), choice(text=bad)], 'SENSITIVE_DATA', 2, mode='implement')

    def test_finals_with_literals_stay_blocked(self):
        bait = self.bait()
        for text in (f'{FINAL}\n`password: "{bait}"`', f'{FINAL}\n```ts\ntoken = "{bait}"\n```',
                     f'{FINAL}\n```yaml\npassword: {bait}\n```', FINAL + '\npassword: hunter'):
            with self.subTest(text=text):
                self.observe([batch(tool()), choice(text=text)], 'SENSITIVE_DATA', 2)
        head = 'diff --git a/src/a.ts b/src/a.ts\n--- a/src/a.ts\n+++ b/src/a.ts\n'
        # The context label is harmless on the old side only.
        for body in (f'@@ -1 +1 @@\n-x\n+password: "{bait}",\n',
                     f'@@ -1,2 +1,2 @@\n password:\n-  row.password,\n+  "{bait}",\n'):
            with self.subTest(body=body):
                self.observe([batch(tool()), choice(text=head + body)], 'SENSITIVE_DATA', 2, mode='implement')

    def test_literal_in_source_never_leaves(self):
        # Offline.observe also asserts that no bait reaches a request, log or output.
        for literal in (f'const password = "{self.bait()}";', f'const s = {{ token: x || "{self.bait()}" }};',
                        f'// secret: {self.bait()}'):
            self.file.write_text(SOURCE + literal + '\n')
            with self.subTest(literal=literal):
                self.observe([batch(tool('a', path='src/login.ts', limit=1), tool('b', 'grep', path='src', query='zod'),
                                    tool('c')), GOOD], 'DONE', 2)
                read, grep, _ = self.results('a', 'b', 'c')
                self.assertEqual(read['error']['code'], 'DENIED')
                self.assertEqual((grep['data'], grep['partial']), ([], True))

    def test_cleared_source_does_not_clear_the_same_line_in_config(self):
        (self.tree/'src/a.ts').write_text('password: session.password\n')
        (self.tree/'src/a.yaml').write_text('password: session.password\n')
        self.observe([batch(tool('a', path='src/a.ts'), tool('b', path='src/a.yaml')), GOOD], 'DONE', 2)
        a, b = self.results('a', 'b')
        self.assertTrue(a['ok'])
        self.assertEqual(b['error']['code'], 'DENIED')

    def test_query_with_a_literal_stops_the_session(self):
        for query in (f'password: "{self.bait()}"', f'token={self.bait()}'):
            with self.subTest(query=query):
                self.observe([batch(tool('a', 'grep', query=query))], 'SENSITIVE_DATA', 1)
