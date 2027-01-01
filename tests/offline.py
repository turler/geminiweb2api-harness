"""CLI boundary observer. Only synthetic inputs, captured wire data stays in RAM."""
import contextlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import uuid
from test_review_regressions import h, MODEL, choice, call, fixture_umask

FINAL = '# Plan\n## Triển khai\nĐọc a.txt.\n## Kiểm thử\nKiểm tra.\n## Nghiệm thu\nĐạt.'
CATALOG = {'data':[{'id':MODEL}]}
GOOD = choice(text=FINAL)

def tool(cid='a', name='read', **args):
    return call(cid, name, json.dumps(args or ({'path':'a.txt'} if name=='read' else {})))

def batch(*calls):
    return choice(list(calls))

def fixture_tmp_owner():
    # A user namespace can map the root-owned sticky /tmp to nobody.
    # Model its normal owner only for that directory, never for fixture files.
    tmp = os.stat('/tmp')
    if tmp.st_uid != 65534 or not tmp.st_mode & stat.S_ISVTX:
        return contextlib.nullcontext()
    fstat = os.fstat
    def metadata(fd):
        result = fstat(fd)
        if os.path.samestat(tmp, result):
            fields = list(result)
            fields[stat.ST_UID] = 0
            return os.stat_result(fields)
        return result
    return patch.object(os, 'fstat', metadata)

def snapshot(root):
    result = {}
    def visit(p):
        s = p.lstat()
        value = None
        if stat.S_ISREG(s.st_mode):
            with p.open('rb') as f:
                value = f.read()
        elif stat.S_ISLNK(s.st_mode):
            value = os.readlink(p)
        result[str(p.relative_to(root))] = (s.st_mode,s.st_mtime_ns,s.st_nlink,s.st_ino,value)
        if stat.S_ISDIR(s.st_mode):
            for child in p.iterdir():
                visit(child)
    visit(root)
    return result

def logical(obj):
    if isinstance(obj,dict):
        for k,v in obj.items():
            yield k
            yield from logical(v)
    if isinstance(obj,list):
        for v in obj:
            yield from logical(v)
    if isinstance(obj,str):
        yield obj
        if obj.lstrip().startswith(('{','[','"')):
            try:
                nested=json.loads(obj)
            except ValueError:
                return
            yield from logical(nested)

class Offline(unittest.TestCase):
    def setUp(self):
        fixture_umask(self)
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        self.tree=self.base/'tree'
        self.tree.mkdir()
        self.home=self.base/'home'
        self.cfg=self.home/'.config/gemini-web2api/config.json'
        self.cfg.parent.mkdir(parents=True)
        self.spec=self.base/'task.md'
        self.spec.write_text('task')
        (self.tree/'a.txt').write_text('hello\n')
        self.baits=[]
        self.key=self.bait()
        self.forbidden=set()
        self.stack=contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(fixture_tmp_owner())
        # Model /tmp on the root filesystem in sandboxes with a private tmp mount.
        # Keep nested mounts and explicit mountinfo fixtures visible.
        mounts=h.verified_mounts()
        if self.base.parent == Path('/tmp') and '/tmp' in mounts:
            verified=h.verified_mounts
            def fixture_mounts():
                current=verified()
                return tuple(m for m in current if m!='/tmp') if current==mounts else current
            self.stack.enter_context(patch.object(h,'verified_mounts',fixture_mounts))
        self.stack.enter_context(patch.object(h.pwd,'getpwuid',return_value=SimpleNamespace(pw_dir=str(self.home))))
        self.stack.enter_context(patch.dict(os.environ,HOME=str(self.base/'decoy'),GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null'))
        self.stack.enter_context(patch('socket.socket.connect',side_effect=AssertionError('network')))
        self.run_no=0

    def bait(self):
        value='M'+uuid.uuid4().hex
        self.baits.append(value)
        return value

    def git(self,*args):
        subprocess.run(['/usr/bin/git','-C',self.tree,'-c','user.name=Fixture','-c','user.email=f@example.invalid',*args],check=True)

    def commit(self,subject='fixture'):
        self.git('init','-q')
        self.git('add','.')
        self.git('commit','-qm',subject)

    def observe(self, replies, reason, posts, *, catalog=None, output=None, root=None, published=False, pre=False, hook=None, mode=None, flags=()):
        self.run_no+=1
        self.out=self.base/('out'+str(self.run_no))
        self.out.mkdir()
        self.plan=Path(output or self.out/'p.md')
        log=Path(str(self.plan)+'.jsonl')
        self.cfg.write_text(json.dumps({'api_keys':[self.key]}))
        self.cfg.chmod(0o600)
        before=snapshot(self.tree)
        self.raw=[]; self.paths=[]; self.attempts=[]; self.children=[]; self.requests=[]; self.tmps=[]
        self.timeouts=[]
        queue=list(catalog if catalog is not None else [CATALOG])+list(replies)
        case=self
        class Connection:
            def __init__(self,host,port,timeout):
                case.assertEqual((host,port),('127.0.0.1',18630))
                case.assertTrue(0<timeout<=5)
                self.sock=SimpleNamespace(settimeout=case.timeouts.append)
            def connect(self): pass
            def close(self): pass
            def request(self,method,endpoint,body,headers):
                case.assertEqual(endpoint,{'POST':'/v1/chat/completions','GET':'/v1/models'}[method])
                case.assertEqual(headers,{'Authorization':'Bearer '+case.key,'Content-Type':'application/json'})
                case.requests.append(method)
                if method=='POST': case.raw.append(bytes(body))
                else: case.assertIsNone(body)
            def getresponse(self):
                case.assertTrue(queue)
                r=queue.pop(0)
                if callable(r): r=r()
                status,value,delay=r if isinstance(r,tuple) else (200,r,None)
                raw=value if isinstance(value,bytes) else h.enc(value)
                return SimpleNamespace(status=status,read=lambda n:raw[:n],getheader=lambda k:delay if k=='Retry-After' else None)
        real_open,real_unlink,spawn=os.open,os.unlink,subprocess.Popen
        def watched(path,flags,*a,**kw):
            self.attempts.append(path)
            fd=real_open(path,flags,*a,**kw)
            resolved=Path(os.readlink('/proc/self/fd/'+str(fd)))
            self.paths.append(resolved)
            if self.tree in resolved.parents or resolved==self.tree:
                self.assertFalse(flags & (os.O_CREAT|os.O_TRUNC|os.O_WRONLY|os.O_RDWR))
            return fd
        def unlink(path,*a,**kw):
            if str(path).endswith('.tmp'):
                p=Path('/proc/self/fd/'+str(kw['dir_fd']))/path
                self.tmps.append(p.read_bytes())
            return real_unlink(path,*a,**kw)
        def child(argv,**kw):
            fixed=['/usr/bin/git','--git-dir=.git','--work-tree=.','--no-pager','--no-optional-locks',
                   '--literal-pathspecs','-c','core.fsmonitor=false','-c','core.hooksPath=/dev/null',
                   '-c','core.untrackedCache=false','-c','log.showSignature=false']
            self.assertEqual(argv[:len(fixed)],fixed)
            words=argv[len(fixed):]
            if words[0]=='cat-file':
                self.assertEqual(len(words),3)
                self.assertIn(words[1],('-s','blob'))
                self.assertRegex(words[2],r'^[0-9a-f]{40}(?:[0-9a-f]{24})?$')
            elif words[0]=='log':
                self.assertEqual(words[:-2],['log','-z','--no-patch','--no-show-signature','--format=%H%x00%cs%x00%s','-n'])
                self.assertEqual(words[-1],'HEAD')
                self.assertIn(int(words[-2]),range(2,217))
            else:
                self.assertIn(words,(['rev-parse','--show-object-format'],['ls-tree','-rz','HEAD'],['ls-files','--stage','-z']))
            self.assertFalse(kw.get('shell'))
            self.assertTrue(kw['start_new_session'])
            self.assertTrue(str(kw['cwd']).startswith('/proc/self/fd/'))
            self.assertTrue(os.path.samefile(kw['cwd'],self.tree))
            self.assertEqual(kw['env']['GIT_ALLOW_PROTOCOL'],'')
            proc=spawn(argv,**kw)
            self.children.append((argv,proc))
            return proc
        stdout,stderr=io.StringIO(),io.StringIO()
        fds=set(os.listdir('/proc/self/fd'))
        with contextlib.ExitStack() as s:
            for patcher in (patch.object(h.http.client,'HTTPConnection',Connection),patch.object(h.os,'open',watched),
                            patch.object(h.os,'unlink',unlink),patch.object(h.subprocess,'Popen',child),
                            contextlib.redirect_stdout(stdout),contextlib.redirect_stderr(stderr)):
                s.enter_context(patcher)
            if hook: hook(s)
            argv=['--worktree',str(root or self.tree),'--output',str(self.plan),'--spec',str(self.spec)]
            if mode: argv.extend(['--mode',mode])
            argv.extend(flags)
            rc=h.main(argv)
        self.assertEqual(set(os.listdir('/proc/self/fd')),fds)
        self.assertEqual(before,snapshot(self.tree))
        self.assertFalse(self.forbidden.intersection(self.paths))
        self.assertFalse(list(self.out.glob('*.tmp')))
        self.assertEqual(len(self.raw),posts,stderr.getvalue())
        if posts:
            self.assertEqual(self.paths.count(self.tree),1)
            self.assertEqual(self.paths.count(self.cfg),1)
        self.assertFalse(queue,stderr.getvalue())
        self.assertEqual(self.requests,['GET']*(len(self.requests)-posts)+['POST']*posts)
        self.assertEqual(stdout.getvalue(),'')
        self.assertEqual(rc==0,reason=='DONE',stderr.getvalue())
        if reason!='DONE':
            self.assertIn(' '+reason,stderr.getvalue())
            self.assertEqual(' PUBLISHED' in stderr.getvalue(),published)
        channels=[stdout.getvalue(),stderr.getvalue()]
        self.events=[]
        if not pre:
            self.assertEqual(log.stat().st_mode & 0o777,0o600)
            channels.append(log.read_text())
            self.events=[json.loads(line) for line in channels[-1].splitlines()]
            channels.extend(logical(self.events))
            if self.events:
                self.assertEqual(len({e['session'] for e in self.events}),1)
                if reason!='DONE': self.assertTrue(stderr.getvalue().startswith(self.events[0]['session']))
        self.bodies=[json.loads(b) for b in self.raw]
        for b,body in zip(self.raw,self.bodies):
            channels.append(b.decode())
            channels.extend(logical(body))
            self.assertLessEqual(len(b),131072)
            if 'tools' in body: self.assertEqual([x['function']['name'] for x in body['tools']],list(h.TOOL_RULES))
        self.assertLessEqual(sum(map(len,self.raw)),h.SESSION_BYTES)
        for argv,proc in self.children:
            self.assertIsNotNone(proc.returncode)
            channels.extend(argv)
        channels.extend(x.decode() for x in self.tmps)
        for x in self.tmps:
            channels.extend(logical(x.decode()))
        if published or reason=='DONE':
            self.assertEqual(self.plan.stat().st_mode & 0o777,0o600)
            channels.append(self.plan.read_text())
            self.assertEqual(self.tmps,[self.plan.read_bytes()])
        elif output is None:
            self.assertFalse(os.path.lexists(self.plan))
        for value in [*self.baits,self.key]:
            self.assertFalse(any(value in x for x in channels),'sentinel escaped')
        return rc

    def results(self,*ids):
        messages=[m for m in self.bodies[-1]['messages'] if m['role']=='tool']
        self.assertEqual([m['tool_call_id'] for m in messages],list(ids))
        return [json.loads(m['content']) for m in messages]
