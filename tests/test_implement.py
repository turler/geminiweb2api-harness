from unittest.mock import patch

from offline import Offline, GOOD, batch, choice, h, tool


DIFF = choice(text='diff --git a/a.txt b/a.txt\n--- a/a.txt\n+++ b/a.txt\n'
                   '@@ -1 +1 @@\n-hello\n+updated\n')


class Implement(Offline):
    def setUp(self):
        super().setUp()
        self.now = 0
        self.enterContext(patch.object(h.time, 'monotonic', lambda: self.now))

    def after(self, seconds, reply):
        def respond():
            self.now += seconds
            return reply
        return respond

    def test_slow_diff_and_target_instruction(self):
        self.spec.write_text('Đọc đúng 1 file tham chiếu. Thay placeholder.\n- ~a.txt\n')
        self.observe([batch(tool()), self.after(121, DIFF)], 'DONE', 2, mode='implement')
        self.assertEqual(self.timeouts, [10, 120, 480])
        self.assertEqual(self.events[-1]['retries'], 0)
        prompt = self.bodies[0]['messages'][0]['content']
        for phrase in ('bắt buộc gọi read', 'từng file đích', 'ngoài số file tham chiếu',
                       'nguyên văn', 'dòng xóa và dòng ngữ cảnh', 'ưu tiên kết quả read'):
            self.assertIn(phrase, prompt)
        self.assertEqual(self.results('a')[0]['data'][0]['text'], 'hello')

    def test_slow_third_turn_publishes_without_replaying_post(self):
        (self.tree/'a.txt').write_text('hello\nworld\n')
        reads = [self.after(12, batch(tool(str(i), path='a.txt', start=i, limit=1)))
                 for i in (1, 2)]
        self.observe([*reads, self.after(300, DIFF)], 'DONE', 3, mode='implement')
        self.assertEqual(self.timeouts, [10, 120, 480, 480])
        self.assertEqual(self.events[-1]['retries'], 0)
        self.assertEqual(self.events[-1]['calls'], 2)

    def test_other_implementation_profiles_keep_original_cap(self):
        for model, effort in ((h.MODELS[0], 'high'), (h.MODELS[1], 'medium')):
            with self.subTest(model=model, effort=effort):
                args = h.parse_args(['--model', model, '--effort', effort, '--mode', 'implement',
                                     '--worktree', str(self.tree), '--spec', 'spec', '--output', 'out'])
                replies = iter([{'data': [{'id': model}]}, dict(batch(tool()), model=model),
                                dict(DIFF, model=model)])
                timeouts = []
                def client(method, endpoint, key, body, timeout):
                    timeouts.append(timeout)
                    return next(replies)
                h.run_session(args, client=client, key=self.key, spec_text='task')
                self.assertEqual(timeouts, [10, 120, 240])

    def test_only_implement_with_evidence_gets_longer_turn(self):
        for mode, first, final, cap in (
            ('plan', batch(tool('a', 'list')), GOOD, 120),
            ('plan', batch(tool()), GOOD, 240),
            ('implement', batch(tool('a', 'list')), DIFF, 120),
            ('implement', batch(tool()), DIFF, 480),
        ):
            with self.subTest(mode=mode, cap=cap):
                rc = self.observe([first, self.after(cap, final)], 'TIMEOUT', 2, mode=mode)
                self.assertEqual(rc, 4)
                self.assertEqual(self.timeouts, [10, 120, cap])
                self.assertEqual(self.events[-1]['retries'], 0)

    def test_session_deadline_clips_diff_turn(self):
        (self.tree/'a.txt').write_text('one\ntwo\nthree\nfour\n')
        reads = [self.after(seconds, batch(tool(str(i), path='a.txt', start=i, limit=1)))
                 for i, seconds in enumerate((110, 430, 430, 430), 1)]
        self.observe([*reads, self.after(100, DIFF)], 'TIMEOUT', 5, mode='implement')
        self.assertEqual(self.timeouts, [10, 120, 480, 480, 480, 100])
        self.assertEqual(self.events[-1]['duration_ms'], 1500000)

    def test_markdown_final_is_repaired_as_diff(self):
        self.observe([batch(tool()), choice(text='# Kế hoạch'), DIFF], 'DONE', 3, mode='implement')
        self.assertIn('diff --git', self.bodies[-1]['messages'][-1]['content'])
        self.assertEqual([e['reason'] for e in self.events if e['event'] == 'invalid_final'], ['NOT_DIFF'])
