"""Offline checks at the implement-mode validation and publish boundaries."""
import unittest

from offline import Offline, batch, choice, h, tool


HEADER = 'diff --git a/a.txt b/a.txt\n--- a/a.txt\n+++ b/a.txt\n'
SMALL = HEADER + '@@ -1 +1 @@\n-hello\n+updated\n'
LARGE = HEADER + '@@ -1 +1,598 @@\n-hello\n' + '+line\n' * 1039
MULTI = (SMALL + '@@ -10,2 +10,3 @@ section\n context\n--- old\n+++ new\n+\n'
         'diff --git a/b.rs b/b.rs\nnew file mode 100644\n--- /dev/null\n+++ b/b.rs\n'
         '@@ -0,0 +1,2 @@\n+one\n+two\n')


class DiffValidation(unittest.TestCase):
    def test_undercount_does_not_hide_tail(self):
        with self.assertRaisesRegex(h.Fail, r'a.txt, hunk #1 .* -1 \+598.* -1 \+1039'):
            h.valid_final(LARGE, mode='implement')

    def test_all_files_and_hunks_including_zero_and_omitted_counts(self):
        self.assertEqual(h.valid_final(MULTI, mode='implement'), MULTI)
        for before, after, location in [
            ('-1 +1', '-2,0 +1', 'a.txt, hunk #1'),
            ('-10,2', '-10,3', 'a.txt, hunk #2'),
            ('+1,2', '+1,3', 'b.rs, hunk #1'),
            ('+1,2', '+1,x', 'b.rs, hunk #1'),
        ]:
            with self.subTest(after=after), self.assertRaisesRegex(h.Fail, location):
                h.valid_final(MULTI.replace(before, after), mode='implement')

    def test_context_and_no_newline_markers(self):
        marker = '\\ No newline at end of file\n'
        diff = HEADER + '@@ -1,4 +1,4 @@\n context\n \n\n-old\n' + marker + '+new\n' + marker
        h.valid_final(diff, mode='implement', max_lines=11)
        with self.assertRaisesRegex(h.Fail, '11 dòng'):
            h.valid_final(diff, mode='implement', max_lines=10)
        with self.assertRaisesRegex(h.Fail, r'thực tế -4 \+4'):
            h.valid_final(diff.replace('1,4', '1,5'), mode='implement')

    def test_limit_is_on_entire_patch_not_additions(self):
        self.assertIsNone(h.diff_line_limit('Dự kiến 4 dòng gồm test và header.'))
        self.assertEqual(h.diff_line_limit('TỐI ĐA **6 dòng**. Tối đa 9 dòng.'), 6)
        h.valid_final(SMALL, mode='implement', max_lines=6)
        h.valid_final(SMALL.rstrip('\n'), mode='implement', max_lines=6)
        with self.assertRaisesRegex(h.Fail, '1044 dòng, tối đa 799'):
            h.valid_final(LARGE.replace('+1,598', '+1,1039'), mode='implement', max_lines=799)
        with self.assertRaisesRegex(h.Fail, '18 dòng'):
            h.valid_final(MULTI, mode='implement', max_lines=17)


class DiffRepair(Offline):
    def test_single_feedback_turn_reports_both_errors_and_only_publishes_fix(self):
        self.spec.write_text('Dự kiến 560 dòng gồm test và header, tối đa 799 dòng.')
        self.observe([batch(tool()), choice(text=LARGE), choice(text=SMALL)], 'DONE', 3, mode='implement')
        feedback = self.bodies[-1]['messages'][-1]['content']
        for part in ('a.txt', 'hunk #1', '-1 +598', '-1 +1039', '1044 dòng', '799 dòng'):
            self.assertIn(part, feedback)
        self.assertEqual(self.plan.read_text(), SMALL)
        self.assertEqual(self.events[-1]['retries'], 0)
        self.assertNotIn('a.txt', str(self.events))
        reject, = [e for e in self.events if e['event'] == 'invalid_diff']
        self.assertEqual((reject['error'], reject['file_no'], reject['hunk']), ('HUNK_COUNT', 1, 1))
        self.assertEqual((reject['declared'], reject['actual']), ([1, 598], [1, 1039]))
        self.assertEqual(sum(e['event'] == 'prepublish' for e in self.events), 1)

    def test_bad_hunk_without_spec_cap_never_publishes(self):
        bad = MULTI.replace('+1,2', '+1,1')
        self.observe([batch(tool()), choice(text=bad), choice(text=bad)],
                     'INVALID_FINAL', 3, mode='implement')
        self.assertIn('b.rs, hunk #1', self.bodies[-1]['messages'][-1]['content'])
        self.assertFalse(any(e['event'] == 'prepublish' for e in self.events))

    def test_custom_limit_and_failed_repair_never_publish(self):
        self.spec.write_text('Diff tối đa 5 dòng.')
        self.observe([batch(tool()), choice(text=SMALL), choice(text=SMALL)],
                     'INVALID_FINAL', 3, mode='implement')
        rejects = [e for e in self.events if e['event'] == 'invalid_diff']
        self.assertEqual([(e['lines'], e['max_lines']) for e in rejects], [(6, 5), (6, 5)])
        self.assertFalse(any(e['event'] == 'prepublish' for e in self.events))
        self.assertEqual(self.events[-1]['retries'], 0)
