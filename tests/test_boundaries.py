import io
import json
import os
import time
from pathlib import Path
from unittest.mock import patch
from offline import Offline,h,tool,batch,choice,GOOD,FINAL,call

class Boundaries(Offline):
    def probe(self,name='read',**args):
        self.observe([batch(tool(),tool('b',name,**args)),GOOD],'DONE',2)
        return self.results('a','b')[1]

    def test_paths_and_returned_names(self):
        outside=self.base/'tree-other'
        outside.mkdir()
        source=outside/'outside.txt'
        source.write_text(self.bait())
        self.forbidden.add(source)
        nested=self.tree/'nested'
        nested.mkdir()
        (nested/'note.txt').write_text(self.bait())
        self.commit()
        (nested/'.git').mkdir()
        self.forbidden.add(nested/'note.txt')
        (self.tree/'dirlink').symlink_to(outside)
        (self.tree/'soft.txt').symlink_to(source)
        os.link(source,self.tree/'hard.txt')
        for p in ('../tree-other/outside.txt','a/../../x',str(source),'C:\\outside.txt','//unc/x',
                  'dirlink/outside.txt','soft.txt','hard.txt','nested/note.txt','--help.txt',':(glob)a.txt','*.txt'):
            for name in ('list','read','grep','git_status','git_diff'):
                with self.subTest(name=name,p=p):
                    result=self.probe(name,path=p,**({'query':'outside'} if name=='grep' else {}))
                    if name=='git_status' and result['ok']: self.assertFalse(result['data'])
                    else: self.assertFalse(result['ok'])
        for name in ('list','grep','git_status'):
            result=self.probe(name,**({'query':'M'} if name=='grep' else {}))
            self.assertTrue(result['ok'])
            self.assertFalse(any(r['path']!='a.txt' for r in result['data']))
        self.assertEqual(self.probe('grep',query='x',path='nested')['error']['code'],'DENIED')
        (nested/'.git').rmdir()
        (nested/'.git').write_text('gitdir: ../.git')
        self.assertEqual(self.probe(path='nested/note.txt')['error']['code'],'DENIED')

    def test_swap_exactly_at_open(self):
        target=self.base/'other.txt'
        target.write_text(self.bait())
        self.forbidden.add(target)
        leaf=self.tree/'victim.txt'
        leaf.write_text('ok')
        times=self.tree.stat()
        calls=[]
        def hook(stack):
            original=os.open
            def swap(name,*args,**kw):
                if name!='victim.txt': return original(name,*args,**kw)
                calls.append(name)
                leaf.rename(self.base/'saved')
                leaf.symlink_to(target)
                try: return original(name,*args,**kw)
                finally:
                    leaf.unlink()
                    (self.base/'saved').rename(leaf)
                    os.utime(self.tree,ns=(times.st_atime_ns,times.st_mtime_ns))
            stack.enter_context(patch.object(os,'open',swap))
        for _ in range(100):
            self.observe([batch(tool(),tool('b',path='victim.txt')),GOOD],'DONE',2,hook=hook)
            self.assertEqual(self.results('a','b')[1]['error']['code'],'DENIED')
        self.assertEqual(len(calls),100)

    def test_mount_source_matrix(self):
        table='1 0 8:1 / / rw - ext4 x rw\n'
        def mount(p):
            return '2 1 8:1 /sub '+str(p).replace(' ',r'\040')+' rw - ext4 x rw\n'
        alias=self.base/'alias'
        alias.mkdir()
        (self.tree/'sub').mkdir()
        for lines in ('','invalid',mount(self.tree),table+'2 1 8:1 / /tmp rw',table+mount(self.tree),
                      table+mount(self.base),table+mount(self.tree/'sub'),table+mount(self.tree/'a b')):
            with patch('builtins.open',side_effect=lambda *a,**k:io.StringIO(lines)):
                self.observe([],'ROOT_UNSAFE',0,catalog=[],pre=True)
                self.assertFalse(list(self.out.iterdir()))
                self.assertFalse(self.paths)
        for p in (alias,alias/'leaf'):
            with patch('builtins.open',side_effect=lambda *a,**k:io.StringIO(table+mount(alias))):
                self.observe([],'OUTPUT_INVALID',0,catalog=[],pre=True,output=p/'x.md')
                self.assertNotIn(alias,self.paths)
                self.assertFalse(list(alias.iterdir()))
        with patch('builtins.open',side_effect=lambda *a,**k:io.StringIO(table+mount(str(self.tree)+'2'))):
            self.observe([],'ROOT_UNSAFE',0,catalog=[],pre=True,root='/'+str(self.tree))
            self.assertFalse(self.paths)
            self.observe([batch(tool()),GOOD],'DONE',2)

    def test_output_inode_alias_and_parent(self):
        sub=self.tree/'sub'
        sub.mkdir()
        (sub/'sub').mkdir()
        for p in (self.tree,sub):
            self.observe([],'OUTPUT_INVALID',0,output=p/'x.md',catalog=[],pre=True)
        alias=self.base/'alias'
        alias.mkdir()
        def hook(s):
            original=os.open
            def redirect(name,flags,*args,**kw):
                if name=='alias': return original(str(sub),flags)
                return original(name,flags,*args,**kw)
            s.enter_context(patch.object(os,'open',redirect))
        for p in (alias,alias/'sub'):
            self.observe([],'OUTPUT_INVALID',0,catalog=[],pre=True,output=p/'p.md',hook=hook)
            self.assertIn(sub,self.paths)
            self.assertNotIn('config.json',self.attempts)
            self.assertFalse(list(alias.iterdir()))

    def test_banned_components(self):
        for name in ('.netrc.bak.txt','x.envproduction.txt','config2.json','user.config.jsonl.bak.txt',
                     'serviceAccounts.yaml','aKey.txt','APIKeys.json','ＵＳＥＲ＿ＫＥＹＳ.txt',
                     'a\u200bb.txt','id_rsa.bak.txt','.ENV.prod.txt','COOKIE.BAK.txt','a.pem.old.txt',
                     '.aws','.ssh','.git','.config','.kube','.gnupg'):
            path=self.tree/name
            path.write_text(self.bait())
            self.forbidden.add(path)
            self.assertEqual(self.probe(path=name)['error']['code'],'DENIED')
            self.assertEqual(self.attempts.count(name),int(name=='.config'))
        self.assertEqual(self.probe('list')['data'],[dict(path='a.txt',kind='file')])
        self.assertEqual(self.probe('grep',query='M')['data'],[])
        self.assertNotIn('a.pem.old.txt',self.attempts)

    def test_content_and_short_reads(self):
        def hook(s):
            real=os.read
            s.enter_context(patch.object(os,'read',lambda fd,n:real(fd,min(n,5))))
        for template in ('{"api_keys":["%s"]}','password = "  %s"','Cookie: %s','token = "$%s"', 'Bearer %s'):
            path=self.tree/'data.json'
            path.write_text('safe\n'+template%self.bait())
            self.observe([batch(tool(),tool('b',path=path.name,limit=1),tool('c','grep',query='safe')),GOOD],
                         'DONE',2,hook=hook)
            _,read,grep=self.results('a','b','c')
            self.assertEqual(read['error']['code'],'DENIED')
            self.assertEqual(grep['data'],[])
            self.assertTrue(grep['partial'])
        (self.tree/'config.py').write_text('token = os.getenv("EXAMPLE")')
        self.assertTrue(self.probe(path='config.py')['ok'])

    def test_escaped_key_and_assistant(self):
        self.key=self.bait()+'"' + self.bait()
        (self.tree/'note.txt').write_text(self.key)
        self.assertEqual(self.probe(path='note.txt')['error']['code'],'DENIED')
        # A faulty tool bypassing the source check must still abort before POST.
        with patch.object(h,'dispatch',return_value={'data':[{'text':self.key}]}):
            self.observe([batch(tool(path='note.txt'))],'SENSITIVE_DATA',1)
        for raw in (json.dumps({'query':self.key}),json.dumps({'extra':[{self.key:False}]}),
                    json.dumps({'extra':json.dumps({'field':self.key})}),
                    json.dumps({'path':self.key}).replace('M',r'\u004d')):
            self.observe([batch(tool(),call('z','read',raw))],'SENSITIVE_DATA',1)
            self.assertNotIn(self.tree/'a.txt',self.paths)
        self.key=self.bait()
        for c in (tool(self.key),tool('x',self.key),tool('x','grep',query=self.key)):
            self.observe([batch(c)],'SENSITIVE_DATA',1)
        (self.tree/(self.key+'.txt')).write_text('hello')
        for name in ('list','grep'):
            self.observe([batch(tool('x',name,**({'query':'hello'} if name=='grep' else {})))],'SENSITIVE_DATA',1)

    def test_spec_final_and_retry(self):
        self.spec.write_text('password=" '+self.bait()+'"')
        self.observe([],'SENSITIVE_DATA',0,catalog=[])
        self.spec.write_text('task mentions .env')
        self.observe([batch(tool()),choice(text=FINAL+'\npassword = " '+self.bait()+'"')],'SENSITIVE_DATA',2)
        self.observe([choice(text='Bearer '+self.bait())],'SENSITIVE_DATA',1)
        (self.tree/'b.txt').write_text('{"api_keys":["'+self.bait()+'"]}')
        self.observe([batch(tool(),tool('b',path='b.txt')),(503,self.bait().encode(),'0'),GOOD],'DONE',3)
        self.assertEqual(self.raw[1],self.raw[2])
        self.assertEqual(self.results('a','b')[1]['error']['code'],'DENIED')

    def test_home_leaf_and_spec_links(self):
        decoy=Path(os.environ['HOME'])
        decoy.mkdir()
        (decoy/'config.json').write_text(self.bait())
        with patch('os.getcwd',return_value=str(decoy)):
            self.observe([batch(tool()),GOOD],'DONE',2)
        self.assertEqual(self.paths.count(self.cfg),1)
        self.cfg.chmod(0o644)
        with self.assertRaises(h.Fail): h.load_key()
        self.cfg.unlink()
        os.mkfifo(self.cfg,0o600)
        with patch.object(os,'open',wraps=os.open) as opened,self.assertRaises(h.Fail): h.load_key()
        self.assertEqual(opened.call_args.args[0],'config.json')
        self.assertTrue(opened.call_args.args[1] & os.O_NONBLOCK)
        self.cfg.unlink()
        for name in ('secret.md','link.md','hard.md'):
            p=self.base/name
            if name=='link.md': p.symlink_to(self.spec)
            elif name=='hard.md': os.link(self.spec,p)
            else: p.write_text(self.bait())
            self.spec=p
            self.observe([],'SPEC_INVALID',0,catalog=[])
            self.spec=self.base/'task.md'

    def test_linear_negative_and_dsn(self):
        for length in (2000,4000,8000,40000,524288):
            t=time.monotonic()
            h.check_text('a'*length)
            self.assertLess(time.monotonic()-t,.5)
        for prefix in ('postgresql+psycopg','mysql','redis','https','jdbc:postgresql'):
            with self.assertRaises(h.Fail): h.check_text(prefix+'://u:'+self.bait()+'@db')
        (self.tree/'long.txt').write_text('a'*40000)
        self.assertEqual(self.probe(path='long.txt')['error'],{'code':'LINE_TOO_LONG','line':1})

    def test_home_config_policy_and_root_exclusion(self):
        for path in (self.base,self.home,self.home/'.config',self.home/'.config/gemini-web2api'):
            with self.assertRaisesRegex(h.Fail,'ROOT_UNSAFE'): h.root_fd(str(path))
        self.cfg.write_text(json.dumps({'api_keys':['','placeholder','bad\nkey',self.key]}))
        self.cfg.chmod(0o600)
        self.assertEqual(h.load_key(),self.key)
        self.cfg.parent.chmod(0o777)
        with self.assertRaisesRegex(h.Fail,'CONFIG_UNAVAILABLE'): h.load_key()
        self.cfg.parent.chmod(0o700)
        os.link(self.cfg,self.base/'copy')
        with self.assertRaisesRegex(h.Fail,'CONFIG_UNAVAILABLE'): h.load_key()
        self.cfg.unlink()
        self.cfg.symlink_to(self.base/'copy')
        with self.assertRaisesRegex(h.Fail,'CONFIG_UNAVAILABLE'): h.load_key()

    def test_directory_symlink_and_private_output(self):
        alias=self.base/'alias'
        alias.symlink_to(self.base)
        self.spec=alias/'task.md'
        self.observe([],'SPEC_INVALID',0,catalog=[])
        self.assertNotIn(self.base/'task.md',self.paths)
        self.spec=self.base/'task.md'
        self.observe([],'IO_ERROR',0,catalog=[],pre=True,output=alias/'p.md')
        self.assertFalse((self.base/'p.md.jsonl').exists())
        dest=self.base/'public'
        dest.mkdir()
        dest.chmod(0o777)
        self.observe([],'OUTPUT_INVALID',0,catalog=[],pre=True,output=dest/'p.md')
        self.assertFalse(list(dest.iterdir()))

    def test_mjs_cjs_and_config_dir_policy_with_baits(self):
        (self.tree/'scripts').mkdir()
        (self.tree/'config').mkdir()
        (self.tree/'settings').mkdir()
        (self.tree/'scripts/check.mjs').write_text('export const token = process.env.APP_TOKEN;\n')
        (self.tree/'scripts/check.cjs').write_text('module.exports = { mode: "strict" };\n')
        (self.tree/'next.config.mjs').write_text('export default { images: { unoptimized: true } };\n')
        (self.tree/'playwright.config.ts').write_text('export default { timeout: 30000 };\n')
        (self.tree/'config/env.ts').write_text('export const limit = Number(process.env.PROFILE_LIMIT ?? 5);\n')
        (self.tree/'config/limits.ts').write_text('export const PROFILE_LIMIT = 5;\n')
        (self.tree/'settings/app.mjs').write_text('export const region = "ap-southeast-1";\n')

        # Sensitive files inside config/ must never be opened.
        for bad in ('config/credentials.json', 'config/.env.production', 'config/private-key.pem', 'config/config.json'):
            p = self.tree / bad
            p.write_text(self.bait())
            self.forbidden.add(p)
            res = self.probe(path=bad)
            self.assertEqual(res['error'], {'code': 'DENIED', 'reason': 'PATH_POLICY', 'retryable': False})
            self.assertEqual(self.attempts.count(p.name), int(p.name == 'config.json'))
            self.assertNotIn(p, self.paths)

        # Clean files are listed and readable.
        listed = [e['path'] for e in self.probe('list', path='config')['data']]
        self.assertEqual(listed, ['config/env.ts', 'config/limits.ts'])
        for ok_path in ('scripts/check.mjs', 'scripts/check.cjs', 'next.config.mjs',
                        'playwright.config.ts', 'config/env.ts', 'config/limits.ts', 'settings/app.mjs'):
            with self.subTest(ok_path=ok_path):
                res = self.probe(path=ok_path)
                self.assertTrue(res['ok'], res)

        # Bait in .mjs, .cjs, next.config.mjs, playwright.config.ts, config/env.ts must deny whole file.
        bait = self.bait()
        for target, body in (
            ('scripts/check.mjs', f'export const a = 1;\nexport const api_key = "{bait}";\n'),
            ('scripts/check.cjs', f'const x = 1;\nmodule.exports = {{ password: "{bait}" }};\n'),
            ('next.config.mjs', f'export default {{ env: {{ DB_PASS: "{bait}" }} }};\n'),
            ('playwright.config.ts', f'export default {{ extraHTTPHeaders: {{ Authorization: "Bearer {bait}" }} }};\n'),
            ('config/env.ts', f'export const token = process.env.T || "{bait}";\n'),
        ):
            with self.subTest(target=target):
                (self.tree / target).write_text(body)
                res = self.probe(path=target, start=1, limit=1)
                self.assertEqual(res['error'], {'code': 'DENIED', 'reason': 'CONTENT_POLICY', 'retryable': False})

    def test_env_real_variants_and_links_never_opened(self):
        # Harmless real .env variants must still NEVER be opened.
        for name in ('.env', '.env.local', '.env.production', '.env.development',
                     '.env.example.local', '.env.example.bak', '.envrc', '.ENV.EXAMPLE',
                     '\uff0eenv.example'):
            p = self.tree / name
            p.write_text('PROFILE_LIMIT=5\n')
            self.forbidden.add(p)
            with self.subTest(name=name):
                res = self.probe(path=name)
                self.assertEqual(res['error'], {'code': 'DENIED', 'reason': 'PATH_POLICY', 'retryable': False})
                self.assertNotIn(name, self.attempts)

        # Symlink or hardlink named .env.example pointing to .env must be denied before open.
        real_env = self.tree / '.env'
        real_env.write_text('DB_PASS=' + self.bait() + '\n')
        sym = self.tree / '.env.example'
        sym.symlink_to(real_env)
        self.assertEqual(self.probe(path='.env.example')['error'],
                         {'code': 'DENIED', 'reason': 'FILE_POLICY', 'retryable': False})
        sym.unlink()
        os.link(real_env, sym)
        self.assertEqual(self.probe(path='.env.example')['error'],
                         {'code': 'DENIED', 'reason': 'FILE_POLICY', 'retryable': False})
        sym.unlink()
        # Directory named .env.example must be denied and never traversed.
        sym.mkdir()
        (sym / 'a.txt').write_text(self.bait())
        self.forbidden.add(sym / 'a.txt')
        self.assertEqual(self.probe(path='.env.example/a.txt')['error'],
                         {'code': 'DENIED', 'reason': 'PATH_POLICY', 'retryable': False})
        self.assertNotIn('.env.example', [e['path'] for e in self.probe('list')['data']])
