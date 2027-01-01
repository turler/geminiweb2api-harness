"""LABEL false denials seen on Astro: cut hunks, catalogs and docs in a diff, specs, test fixtures."""
import unittest
from offline import Offline,h,batch,choice,tool

HEX='9f86d081884c7d659a2feaa0c55ad015'
STRONG='Xk9mQ2vL8pR4tW7z'
# Joined so that this file does not hold a credential shape of its own.
SK='sk-'+'a1b2c3d4e5f6g7h8'

def diff(path,*hunks,mark='+'):
    """A diff of separate hunks. Each is a heading and the added text."""
    out=f'diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n'
    for i,hunk in enumerate(hunks):
        heading,text=hunk if isinstance(hunk,tuple) else ('',hunk)
        lines=text.split('\n')
        at=1+100*i
        old,new=(0 if mark==x else len(lines) for x in '+-')
        out+=f'@@ -{at},{old} +{at},{new} @@{heading and " "+heading}\n'+''.join(mark+x+'\n' for x in lines)
    return out

ALLOW=(
    # A value that is still open where its hunk ends. The next hunk is other code.
    diff('a/b.py','    body_token = (','    return 1'), diff('a/b.py','    out_tokens = count(\n        a,','x = [1, 2]'),
    diff('a/b.ts','const LAYER_KEYS = [\n  "time",','  return null;\n}'),
    # The heading of a hunk is a line of its own, cut by Git.
    diff('a/b.tsx',('const SECTION_KEYS = [','  "intro",')), diff('a/b.py',('_DEFAULT_KEY: tuple[str, str] = ("moc", "duong")','x = 1')),
    # A hunk that starts inside a docstring or a block comment.
    diff('a/b.py','    counted as usual.\n    """\n    return f(\n        output_tokens=max(0, int(limit)),\n    )'),
    diff('a/b.py','    text.\n    """\n\nasync def mark(redis, key: str) -> bool:\n    return True'),
    diff('a/b.ts','   * closes here. */\nconst token = await read(req);'),
    # Translation catalogs.
    diff('messages/vi.json','    "showPassword": "Hiện mật khẩu",\n    "INVALID_ACCESS_TOKEN": "Phiên đã hết hạn. Vui lòng đăng nhập lại.",'),
    diff('messages/en.json','    "changePassword": {\n      "title": "Change your password"\n    },\n    "ok": "OK"'),
    # Documentation.
    diff('docs/a.md','Keeps the `#token=...` fragment and `#token=<raw>`.'),
)
DENY=(
    diff('a/b.py','    body_token = (\n        "hunter2"'), diff('a/b.py','    body_token = f(a, "hunter2",'),
    diff('a/b.py',('token = "hunter2"','x = 1')), diff('a/b.py',('API_KEYS = ["hunter2"','x = 1')),
    diff('a/b.py','    text.\n    """\n    password = "hunter2"'), diff('a/b.py','    """\n    password: hunter\n    """\n    x = """'),
    diff('a/b.ts','   * closes. */\nconst token = "hunter2";'), diff('a/b.ts','   * password: hunter\n   */'),
    diff('messages/vi.json','    "password": "hunter2",'), diff('messages/vi.json',f'    "token": "{STRONG}",'),
    diff('messages/vi.json','    "password": {\n      "value": "hunter2"\n    }'),
    diff('messages/vi.json','    "password": "Mật khẩu",\n    "token": "hunter2"'),
    diff('messages/vi.json','    "password": {\n      "list": ["hunter2"]\n    }'), diff('messages/vi.json','    "password": 12345678,'),
    diff('config/vi.json','    "password": "Mật khẩu"'), diff('docs/a.md','password: hunter2'), diff('docs/a.md','`#token=abc123def`'),
    diff('a/b.ts',f'const a = "{SK}";'), diff('messages/vi.json',f'    "note": "{SK}"'), diff('docs/a.md',f'{SK}'),
    diff('.env.example','API_TOKEN=hunter2'),
)
# Hunks that touch are one text, so a literal cannot hide behind the seam.
SEAM=('diff --git a/a/b.py b/a/b.py\n--- a/a/b.py\n+++ b/a/b.py\n@@ -1,0 +1,1 @@\n+password = (\n'
      '@@ -1,0 +2,1 @@\n+    "hunter2")\n')

SOURCE_ALLOW={
    'src/a.py':[
        'h = {"X-CSRF-Token": payload["csrf_token"], **ORIGIN}', 'token = issued.json()["code"]',
        'turnstile_token: str | None = Field(\n    default=None,\n    description=(\n        "Anti-bot token (required for guest "\n        "chat requests)."\n    ),\n)',
        'tokens: Mapped[int] = column(Integer, server_default="0")', '# Turn 1 (first turn -> max_tokens=2000)',
        '# max_tokens=FIRST_TURN_MAX_OUTPUT_TOKENS, zero PII', '"""Usage.\n\n- Input tokens: ``estimated_prompt_tokens`` computed first.\n"""',
        '"""Joined with ``&`` as ``key=value``."""', '# Password link (verbatim #token= fragment)',
        'SAFE_CONTEXT_KEYS: frozenset[str] = frozenset(\n    {"request_id", "client_secret", "csrf_token"}\n)',
        'FEATURE_KEY: str = "can_luong"', '_SIGN_TO_KEY: dict[str, str] = {"Aries": "aries"}'],
    'src/a.ts':['// Strip #token= / ?token= from the address bar','export const LANG_DRAFT_KEY = "app_form_draft_v1";',
                'const ERROR_CODE_KEYS: Record<string, string> = {\n  INVALID_ACCESS_TOKEN: "unauthorized",\n};'],
    'tests/test_a.py':['V(valid_token="guest-ok-token")','x = {"turnstile_token": "some-token"}','P(token="t", new_password="p")'],
    'src/a.test.ts':['csrf_token: "csrf-123",','access_token: "a",','document.cookie = "app_csrf=test-csrf-token; path=/";',
                     'headers: { Cookie: "app_locale=vi" }','cookies: { app_locale: "en" },'],
}
SOURCE_DENY={
    'src/a.py':[
        'token = f()["hunter2"]','token = ["hunterdragon"]','token = Field(default="hunter2", description="The token of a guest")',
        'token = Field(description="hunter2")',f'token = Field(description="the guest value {STRONG}")','token = Field(description="a b c", example="hunter2")',
        '# token=2000hunter','# tokens: hunter2','# password=2000','# token=MAX_TOKENS','"""``key=hunter2``"""','# #token= hunter2','# password= fragment',
        'API_SAFE_KEYS = ["correct_horse"]','SAFE_CONTEXT_KEYS = ["hunter2"]',f'SAFE_KEYS = ["{HEX}"]','PARTNER_KEYS = ["correct_horse"]',
        'SECRET_FEATURE_KEY = "correct_horse"','FEATURE_KEY = "hunter2"',f'_SIGN_TO_KEY = {{"a": "{HEX}"}}',
        'valid_token = "guest-ok-token"','csrf_token = "c-123"'],
    'src/a.ts':['INVALID_ACCESS_TOKEN: "hunter2"','ACCESS_TOKEN: "unauthorized"',f'const X_DRAFT_KEY = "{HEX}";','document.cookie = "app_csrf=test-csrf-token";'],
    'tests/test_a.py':['password="correct-horse"','V(token="hunter-dragon")',f'V(token="token-{HEX}")','V(token="token-hunter2")','password="my-token"'],
    'src/a.test.ts':['document.cookie = "session=hunter2; path=/";',f'Cookie: "app_csrf={STRONG}"','Cookie: "app_locale=vi; session=hunter2"'],
}
SPEC_ALLOW=(
    'lỗi key: premium_ai:error:{chart_id}:{pdf_locale} TTL 1 ngày', '3. test_report: (a) guest token => 401', 'thêm key: chartPage.yearPicker, giữ nguyên key cũ',
    'Summary cache key: wherever summaryCacheKey is built/used in this file,', '    key = dataVersion ? `${chartId}:${dataVersion}` : chartId. Comment:',
    '    "key": "timing",', 'Sửa `token: str` và `token = request.headers.get(name)`.', '```py\ntoken = make_token(user)\n```',
    'giữ `#token=<raw>`; max_tokens=2000', 'Cookie chỉ gửi cùng `credentials: "include"`.',
)
SPEC_DENY=(
    'key: sunshine dragon monkey','key = sunshine','key = a ? "hunter2" : b','API key: wherever the value is hunter2 in this file','key: the value is hunter2 for this file',
    'password: hunter2','token: hunterdragon','password: hunterdragon','`password: hunterdragon`','`token = sunshine`','key: hunter2','key: hunterdragon',
    f'key: premium:{HEX}',f'"key": "{HEX}"','"key": "hunter2"','API key: correct.horse.battery','secret key: correct.horse','api_key: correct.horse',
    '"api_key": "timing"','token => hunter2','password=4012',f'token: {STRONG}','```py\ntoken = "hunter2"\n```','`token = f("hunter2")`',f'dùng {SK}',
    'Authorization: Bearer '+STRONG,'postgresql://u:hunter2@db.internal/x','PASSWORD=sunshine','cookie: session=hunter',
)

class DiffLabels(Offline):
    def check(self,text,ok,**kw):
        with self.subTest(text=text,**{k:v for k,v in kw.items() if k=='path'}):
            if ok: h.check_text(text,**kw)
            else:
                with self.assertRaises(h.SensitiveData): h.check_text(text,**kw)

    def test_diff(self):
        for text in ALLOW: self.check(text,True,implementation=True)
        for text in DENY+(SEAM,): self.check(text,False,implementation=True)

    def test_removed_and_context_lines_are_judged_alike(self):
        for mark in '- ':
            self.check(diff('messages/en.json','    "showPassword": "Show password",',mark=mark),True,implementation=True)
            self.check(diff('messages/en.json','    "showPassword": "hunter2",',mark=mark),False,implementation=True)
            self.check(diff('a/b.py','    body_token = (','x = 1',mark=mark),True,implementation=True)
            self.check(diff('a/b.py','    body_token = ("hunter2"','x = 1',mark=mark),False,implementation=True)

    def test_source(self):
        for table,ok in ((SOURCE_ALLOW,True),(SOURCE_DENY,False)):
            for path,lines in table.items():
                for line in lines:
                    self.check(line,ok,path=path)
                    self.check(diff(path,line),ok,implementation=True)

    def test_spec(self):
        for text in SPEC_ALLOW: self.check(text,True,code=h.spec_labels)
        for text in SPEC_DENY: self.check(text,False,code=h.spec_labels)

    def test_hostile_diff_is_bounded(self):
        import time
        for text in (diff('a/b.py',*['    token = (']*3000), diff('a/b.py','token = ('*20000), diff('messages/vi.json','"password": {\n'*20000),
                     diff('a/b.py',*['"""\n    token: a']*3000)):
            t=time.monotonic()
            try: h.check_text(text,implementation=True)
            except h.SensitiveData: pass
            self.assertLess(time.monotonic()-t,10)

    def test_spec_reaches_the_model_and_secrets_in_it_do_not(self):
        for text in SPEC_ALLOW[:4]:
            self.spec.write_text(text)
            self.observe([batch(tool()),choice(text=diff('a.txt','x'))],'DONE',2,mode='implement')
            self.plan.unlink()
        for text in ('lỗi key: a:{b}\n'+'token: '+self.bait(),'guest token => 401\npassword: "'+self.bait()+'"'):
            self.spec.write_text(text)
            self.observe([],'SENSITIVE_DATA',0,mode='implement',catalog=[])

    def test_final_diff_is_published_or_stopped(self):
        good=diff('messages/en.json','    "showPassword": "Show password",')+diff('a/b.py','    body_token = (','x = 1')
        self.observe([batch(tool()),choice(text=good)],'DONE',2,mode='implement')
        self.assertEqual(self.plan.read_text(),good)
        bad=diff('messages/en.json',f'    "showPassword": "{self.bait()}",')
        self.observe([batch(tool()),choice(text=bad)],'SENSITIVE_DATA',2,mode='implement')

if __name__=='__main__': unittest.main()
