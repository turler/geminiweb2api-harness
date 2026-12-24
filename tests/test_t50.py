"""Offline screening of synthetic documentation and parser snippets."""
from itertools import product

from offline import Offline, batch, choice, h, tool


def addition(path, line):
    count = line.count('\n') + 1
    body = line.replace('\n', '\n+')
    return (f'diff --git a/{path} b/{path}\nnew file mode 100644\n'
            f'--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{count} @@\n+{body}\n')


class T50(Offline):
    def test_third_turn_documentation_and_literals(self):
        self.spec.write_text('T50. 8 dạng lệnh, funding, hash. Tối đa 799 dòng.')
        for name in ('cli', 'access', 'receipt'):
            (self.tree/f'{name}.rs').write_text(f'// {name}\n')
        reads = [batch(tool('a', path='cli.rs'), tool('b', path='access.rs')),
                 batch(tool('c', path='receipt.rs'))]
        diff = (addition('sample.md', 'Nhãn `token:`, hash và funding.') +
                addition('sample.rs', 'assert!(text.contains("secret:"));'))
        self.observe([*reads, choice(text=diff)], 'DONE', 3, mode='implement')
        self.assertTrue(all(r['ok'] for r in self.results('a', 'b', 'c')))
        self.assertEqual(self.plan.read_text(), diff)

    def test_label_only(self):
        for line in ('hash: funding, token, key, secret', 'Tên trường “hash” và "token:".',
                     'Các nhãn `API key=`, `secret:`.', 'let labels = ["token=", "secret:", "hash"];',
                     'assert!(text.contains("key: "));', 'let tokens: Vec<_> = line.split_whitespace().collect();',
                     'let tokens: Vec<&str> = line.split_whitespace().collect();',
                     'fn example(key: &Key) { assert!(key == &Key::Default); }'):
            with self.subTest(line=line):
                h.valid_final(addition('sample.md', line), mode='implement')

    def test_value_or_ambiguous_label_stays_blocked(self):
        for line in ('`token: sample`', '**Token:** sample', '`token:` sample', 'secret:\n  sample',
                     'text.contains("secret: sample")', '"token:" + value', '"token": "sample"',
                     'let tokens: Vec<&str> = vec!["sample"];', 'let token = "sample";',
                     'let labels = ["token=", "password=sample"];', 'api_key = "sample"', 'key = "sample"',
                     '"secret="."sample"', 'text.contains("token: sample")', '{"key": "sample"}', 'key: sample',
                     'Nhãn `token:`, access_token=sample', r'to\u006ben: sample'):
            with self.subTest(line=line), self.assertRaises(h.SensitiveData) as error:
                h.check_text(line)
            self.assertEqual(error.exception.rule, 'LABEL')

    def test_other_rules_still_apply_to_documentation(self):
        for rule, value in (('TOKEN', 'Bearer '+self.bait()),
                            ('DSN', 'db://user:'+self.bait()+'@example.invalid'),
                            ('SESSION_KEY', self.key)):
            with self.subTest(rule=rule), self.assertRaises(h.SensitiveData) as error:
                h.valid_final(addition('sample.md', 'Nhãn `secret:`, '+value), self.key, 'implement')
            self.assertEqual(error.exception.rule, rule)

    def test_second_turn_examples_in_implementation(self):
        diff = (addition('sample.md', '{"key": "<artefact-hash>", "seed": 20261224}') +
                addition('tests/sample.rs', r'assert!(doc.contains("\"key\": \"<key>\""));'))
        self.observe([batch(tool()), choice(text=diff)], 'DONE', 2, mode='implement')
        self.assertEqual(self.plan.read_text(), diff)

    def test_documentation_examples(self):
        for line in ('{"hash": "<artefact-hash>", "seed": 20261224}',
                     'root: /etc/em-sdr15/v1.json', 'path=home/manifests/{is,t1,t2}.json',
                     'home: home/results/<run>', '| hash: mã kiểm tra | seed: 20261224 |',
                     '| key: tên trường |', '| key: | tên trường |', '|`key:`| tên trường |',
                     '| **Key:** tên trường |', '| token: thành phần của lệnh |',
                     '`key: <path>`', 'secret: <...>', '{"token": "<placeholder>"}',
                     '{"key": "<key>", "key": "{...}"}',
                     *['{"key": "' + v + '"}' for v in ('<...>', '{key}', 'XXX', 'example')]):
            with self.subTest(line=line):
                h.valid_final(addition('sample.md', line), mode='implement')
        for line in ('assert!(doc.contains("key: <path>"));', 'assert!(doc.contains("key: tên trường"));',
                     'let tokens: Vec<_> = line.trim().split_whitespace().collect();'):
            with self.subTest(line=line):
                h.valid_final(addition('tests/sample.rs', line), mode='implement')

    def test_examples_scoped_to_added_docs_and_test_literals(self):
        field = '{"key": "<key>"}'
        literal = 'assert!(doc.contains("key: <path>"));'
        for text in (field, literal, addition('sample.md', field)):
            with self.subTest(text=text), self.assertRaises(h.SensitiveData):
                h.check_text(text)
        for diff in (addition('data.json', field), addition('src/lib.rs', literal),
                     addition('tests/sample.rs', 'let key = "<key>";'),
                     addition('sample.md', field) + addition('data.json', field),
                     addition('sample.md', field).replace('+'+field, '-'+field)):
            with self.subTest(diff=diff), self.assertRaises(h.SensitiveData):
                h.valid_final(diff, mode='implement')

    def test_ambiguous_and_mixed_examples(self):
        for line in ('key: home/results/<run>', 'key: 20261224', 'key: <ab91cz07>',
                     '{"key": "exampleXYZ"}', '{"password": "example"}', '{"secret": "XXX"}',
                     'token: <token>suffix', 'secret: {secret} + value', '| key: tên trường khác |',
                     '| key: | sample |', '{"key": "<key>" + "sample"}',
                     '{"key": "<key>", "password": "sample"}',
                     r'{"key": "{key}", "to\u006ben": "sample"}',
                     'let tokens: Vec<_> = "sample".trim().split_whitespace().collect();',
                     *[f'{{"{name}": "{self.bait()}"}}' for name in ('key','token','password','secret')]):
            with self.subTest(line=line), self.assertRaises(h.SensitiveData) as error:
                h.valid_final(addition('sample.md', line), mode='implement')
            self.assertEqual(error.exception.rule, 'LABEL')
        for line in ('assert!(doc.contains("token: sample"));',
                     'assert!(doc.contains("key: <path>")); let secret = "sample";',
                     r'assert!(doc.contains("\"key\": \"sample\""));'):
            with self.subTest(line=line), self.assertRaises(h.SensitiveData):
                h.valid_final(addition('tests/sample.rs', line), mode='implement')

    def test_fix5_assignment_matrix(self):
        labels = ('key','api_key','access-key','privateKey','signing_key',
                  'token','secret','password','cookie','credential')
        for name, sep, fmt, value in product(labels, '=:', ('{}','"{}"','`{}`'),
                                              ('sample','"sample"',"'sample'",'\n  sample')):
            line = fmt.format(name+sep+value)
            with self.subTest(line=line):
                with self.assertRaises(h.SensitiveData) as raw:
                    h.check_text(line)
                with self.assertRaises(h.SensitiveData) as diff:
                    h.valid_final(addition('sample.md', line), mode='implement')
                for error in (raw.exception, diff.exception):
                    self.assertEqual((error.rule, error.layer), ('LABEL', 0))
