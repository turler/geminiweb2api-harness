"""Git gate integration tests with disposable, registered worktrees."""
from contextlib import contextmanager
import os
from unittest.mock import patch

from offline import GOOD, Offline, batch, h, snapshot, tool


class LinkedWorktree(Offline):
    def setUp(self):
        super().setUp()
        self.commit()
        self.main = self.tree
        self.common = self.main / '.git'
        linked = self.base / 'review'
        self.git('worktree', 'add', '-q', '-b', 'review', linked)
        self.tree = linked
        self.dotgit = linked / '.git'
        self.admin = self.common / 'worktrees' / 'review'
        self.config = self.common / 'config'

    def query(self, name='git_status', **args):
        self.observe([batch(tool(), tool('b', name, **args)), GOOD], 'DONE', 2)
        return self.results('a', 'b')[1]

    def rejected(self, reason=None):
        result = self.query('git_log')
        self.assertFalse(self.children)
        self.assertEqual(result['error']['code'], 'GIT_UNAVAILABLE')
        if reason:
            self.assertEqual(result['error']['reason'], reason)

    def test_linked_head_index_disk_and_main(self):
        self.git('config', 'branch.review.vscode-merge-base', 'origin/main')
        path = self.tree / 'a.txt'
        path.write_text('linked\n')
        self.git('commit', '-qam', 'linked only')
        path.write_text('staged\n')
        self.git('add', 'a.txt')
        path.write_text('disk\n')
        before = snapshot(self.main)
        status = self.query()
        self.assertTrue(status['ok'], status)
        self.assertEqual(status['data'], [dict(path='a.txt', x='M', y='M')])
        for staged, old, new in ((True, 'linked', 'staged'), (False, 'staged', 'disk')):
            result = self.query('git_diff', path='a.txt', staged=staged)
            lines = [row['text'] for row in result['data']]
            self.assertEqual(lines[-2:], ['-' + old + '\n', '+' + new + '\n'])
        self.assertEqual(self.query('git_log')['data'][0]['subject'], 'linked only')
        self.assertEqual(snapshot(self.main), before)
        self.tree = self.main
        self.assertEqual(self.query()['data'], [])
        self.assertEqual(self.query('git_log')['data'][0]['subject'], 'fixture')

    def test_relative_gitfile_and_unrelated_metadata(self):
        self.dotgit.write_text('gitdir: ' + os.path.relpath(self.admin, self.tree) + '\n')
        (self.admin / 'gitdir').write_text(os.path.relpath(self.dotgit, self.admin) + '\n')
        (self.admin / 'commondir').write_text(str(self.common) + '\n')
        self.git('worktree', 'add', '-q', '--detach', self.base / 'other')
        for name in ('hooks', 'gk', 'kilo', 'worktrees/other'):
            directory = self.common / name
            directory.mkdir(exist_ok=True)
            (directory / 'ignored').symlink_to(self.base / 'missing')
            self.forbidden.add(directory)
        self.assertTrue(self.query('git_log')['ok'])

    def test_secrets_in_head_index_disk_subject_and_path(self):
        path = self.tree / 'data.txt'
        secret = 'password="' + self.bait() + '"\n'
        path.write_text(secret)
        hidden = self.tree / '.env'
        hidden.write_text('safe\n')
        self.git('add', '.')
        self.git('commit', '-qm', self.bait() + ' config.json')
        self.link_objects((self.common / 'objects').glob('??/*'))
        hidden.unlink()
        path.write_text('clean\n')
        self.assertEqual(self.query('git_log')['data'][0]['subject'], '[filtered]')
        status = self.query()
        self.assertTrue(status['partial'])
        self.assertEqual([r['path'] for r in status['data']], ['data.txt'])
        for content in ('clean\n', secret):
            path.write_text(content)
            for staged in (False, True):
                if staged:
                    self.git('add', 'data.txt')
                result = self.query('git_diff', path='data.txt', staged=staged)
                self.assertEqual(result['error']['code'], 'DENIED')
            if content != secret:
                self.git('commit', '-qm', 'clean')

    def test_config_rejected_before_git(self):
        original = self.config.read_text()
        for setting in ('[include]\n path', '[includeIf "gitdir:*"]\n path',
                        '[core]\n fsmonitor', '[filter "demo"]\n process',
                        '[core "extra"]\n bare', '[diff "demo"]\n textconv',
                        '[remote "origin"]\n promisor', '[branch "review"]\n unknown'):
            with self.subTest(setting=setting):
                value = 'false' if setting.endswith(' bare') else self.bait()
                self.config.write_text(original + setting + ' = ' + value + '\n')
                self.rejected('CONFIG_POLICY')

    def test_unsupported_stores(self):
        for name in ('objects/info/alternates', 'objects/info/http-alternates',
                     'objects/pack/x.promisor', 'info/grafts', 'shallow',
                     'config.worktree', 'commondir', 'worktrees/review/config.worktree'):
            with self.subTest(name=name):
                path = self.common / name
                path.touch()
                try:
                    self.rejected('METADATA_POLICY')
                finally:
                    path.unlink()

    def test_redirects_and_backlink(self):
        self.git('worktree', 'add', '-q', '--detach', self.base / 'other')
        alias = self.base / 'alias'
        alias.symlink_to(self.main)
        for path, value in (
            (self.dotgit, 'gitdir: ../tree/.git/worktrees/other'),
            (self.dotgit, 'gitdir: ../alias/.git/worktrees/review'),
            (self.dotgit, 'gitdir: ../alias/../tree/.git/worktrees/review'),
            (self.dotgit, 'gitdir: ../tree/.git'),
            (self.dotgit, 'gitdir: ' + str(self.admin) + '\nextra'),
            (self.admin / 'commondir', '../../../..'),
            (self.admin / 'commondir', str(alias / '.git')),
            (self.admin / 'gitdir', str(self.base / 'other/.git')),
        ):
            with self.subTest(path=path, value=value):
                original = path.read_text()
                path.write_text(value + '\n')
                try:
                    self.rejected('WORKTREE_LAYOUT')
                finally:
                    path.write_text(original)

    def metadata_paths(self):
        return (self.dotgit, self.admin / 'commondir', self.admin / 'gitdir',
                self.config, self.admin / 'index', self.admin / 'HEAD',
                self.common / 'worktrees', self.admin, self.common)

    @contextmanager
    def writable(self, path, bits):
        meta = path.stat()
        path.chmod(meta.st_mode | bits)
        try:
            yield meta.st_gid
        finally:
            path.chmod(meta.st_mode)

    def test_effective_group_writable_metadata(self):
        for path in (*self.metadata_paths(), self.main):
            with self.subTest(path=path), self.writable(path, 0o020) as gid:
                self.assertEqual(gid, os.getegid())
                self.assertTrue(self.query('git_log')['ok'])

    def test_foreign_group_writable_metadata(self):
        for path in (*self.metadata_paths(), self.main):
            with self.subTest(path=path), self.writable(path, 0o020) as gid:
                with patch.object(os, 'getegid', return_value=gid + 1):
                    self.rejected()

    def test_other_writable_metadata(self):
        for path in (*self.metadata_paths(), self.main):
            for bits in (0o002, 0o022):
                with self.subTest(path=path, bits=bits), self.writable(path, bits):
                    self.rejected()
        with self.writable(self.main, 0o1002):
            self.rejected('WORKTREE_LAYOUT')

    def test_symlink_metadata(self):
        for path in self.metadata_paths():
            with self.subTest(path=path):
                moved = path.rename(self.base / 'moved')
                path.symlink_to(moved)
                self.rejected()
                path.unlink()
                moved.rename(path)

    def link_objects(self, paths):
        for i, path in enumerate(paths):
            os.link(path, self.base / f'object-{i}')

    def check_shared_objects(self, paths):
        self.link_objects(paths)
        (self.tree / 'a.txt').write_text('changed\n')
        status = self.query()
        self.assertTrue(status['ok'], status)
        self.assertEqual(status['data'], [dict(path='a.txt', x=' ', y='M')])
        self.assertEqual(self.query('git_log')['data'][0]['subject'], 'fixture')
        diff = self.query('git_diff', path='a.txt')
        self.assertIn('-hello\n', [row['text'] for row in diff['data']])

    def test_hardlinked_loose_objects(self):
        objects = list((self.common / 'objects').glob('??/*'))
        self.assertTrue(objects)
        self.check_shared_objects(objects)
        with self.writable(objects[0], 0o002):
            self.rejected('METADATA_POLICY')
        with self.writable(objects[0], 0o020) as gid:
            with patch.object(os, 'getegid', return_value=gid + 1):
                self.rejected('METADATA_POLICY')

    def test_hardlinked_pack_and_index(self):
        self.git('repack', '-adn')
        pack = self.common / 'objects/pack'
        self.check_shared_objects([next(pack.glob('*.pack')), next(pack.glob('*.idx'))])

    def test_hardlinked_commit_graph(self):
        self.git('commit-graph', 'write', '--reachable')
        graph = self.common / 'objects/info/commit-graph'
        self.check_shared_objects([graph])
        with self.writable(graph, 0o002):
            self.rejected('METADATA_POLICY')

    def test_hardlinked_split_commit_graph(self):
        self.git('commit-graph', 'write', '--reachable', '--split')
        directory = self.common / 'objects/info/commit-graphs'
        chain = directory / 'commit-graph-chain'
        graph = next(directory.glob('graph-*.graph'))
        self.check_shared_objects([chain, graph])
        with self.writable(chain, 0o020) as gid:
            with patch.object(os, 'getegid', return_value=gid + 1):
                self.rejected('METADATA_POLICY')
        private = self.admin / 'objects/info/commit-graphs'
        private.mkdir(parents=True)
        os.link(graph, private / graph.name)
        self.rejected('METADATA_POLICY')

    def test_hardlinked_non_objects(self):
        objects = self.common / 'objects'
        source = self.base / 'unrelated'
        source.touch()
        for name in ('ab/HEAD', 'ab/' + '0'*37, 'zz/' + '0'*38,
                     'info/commit-graph-chain', 'info/commit-graphs/commit-graph',
                     'info/commit-graph.lock', 'info/graph-' + 'a'*40 + '.graph',
                     'info/commit-graphs/graph-' + 'a'*39 + '.graph',
                     'info/commit-graphs/graph-' + 'a'*41 + '.graph',
                     'info/commit-graphs/graph-' + 'g'*40 + '.graph',
                     'info/commit-graphs/graph-' + 'a'*64 + '.graph.tmp',
                     'pack/fake.pack', 'pack/pack-' + '0'*40 + '.keep'):
            with self.subTest(name=name):
                path = objects / name
                path.parent.mkdir(exist_ok=True)
                os.link(source, path)
                try:
                    self.rejected('METADATA_POLICY')
                finally:
                    path.unlink()

    def test_hardlinked_metadata(self):
        layout = (self.dotgit, self.admin / 'commondir', self.admin / 'gitdir')
        for path in (*layout, self.config, self.admin / 'index', self.admin / 'HEAD',
                     self.common / 'HEAD', self.common / 'refs/heads/review'):
            with self.subTest(path=path):
                link = self.base / 'hardlink'
                os.link(path, link)
                try:
                    self.rejected('WORKTREE_LAYOUT' if path in layout else 'METADATA_POLICY')
                finally:
                    link.unlink()

    def test_external_mounts(self):
        mounts = h.verified_mounts() + (str(self.common / 'objects'),)
        with patch.object(h, 'verified_mounts', return_value=mounts):
            self.rejected('WORKTREE_LAYOUT')

    def test_git_files_cannot_be_directories(self):
        for path in (self.admin / 'HEAD', self.admin / 'index', self.common / 'packed-refs'):
            with self.subTest(path=path):
                moved = path.rename(self.base / 'original') if path.exists() else None
                path.mkdir()
                try:
                    self.rejected('METADATA_POLICY')
                finally:
                    path.rmdir()
                    if moved:
                        moved.rename(path)

    def test_public_reason_is_closed(self):
        error = h.error_result('GIT_UNAVAILABLE', reason=self.bait())['error']
        self.assertEqual(error, {'code': 'GIT_UNAVAILABLE', 'reason': 'GIT_READ'})
