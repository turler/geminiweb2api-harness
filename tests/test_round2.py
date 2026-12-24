import argparse
import importlib.util
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location('h2', Path(__file__).resolve().parents[1] / 'harness.py')
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)
MODEL = h.MODELS[1]

def arguments(root):
    return argparse.Namespace(model=MODEL, effort='high', worktree=str(root), spec='', output='')

def snapshot(root):
    out = {}
    for base, dirs, files in os.walk(root):
        for name in dirs + files:
            p = Path(base) / name
            st = p.lstat()
            out[str(p.relative_to(root))] = (st.st_mode, st.st_mtime_ns, p.read_bytes() if stat.S_ISREG(st.st_mode) else None)
    return out

class Round2(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ,HOME=self.enterContext(tempfile.TemporaryDirectory()),
                                      GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null'))

    def test_secret_name_and_literal_matrix(self):
        names=('API_KEYS.json','authToken.backup.txt','COOKIE_store.md','myCredentials.yaml','privateKey.py',
               'settings.prod.json.bak','config-prod.toml','x.env.local.txt','serviceAccount.json','passwd.txt')
        for name in names:
            with self.subTest(name=name),self.assertRaises(h.Fail): h.check_path(name,file=True)
        bait='SENTINEL-ROUND2-817263'
        values=(f'password = "{bait}"',f'{{"api_key":"{bait}"}}',f'Cookie: {bait}',f'Bearer {bait}',
                f'postgres://user:{bait}@localhost/db',f'ghp_{bait}')
        for value in values:
            with self.subTest(value=value),self.assertRaises(h.Fail):h.check_text(value)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'normal.py').write_text('safe\n'*250+values[0]+'\n')
            fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
            try:
                with self.assertRaises(h.Fail): h.read_lines(fd,{'path':'normal.py','start':1,'limit':1})
                result=h.grep_text(fd,{'path':'.','query':'safe','case_sensitive':True,'offset':0,'limit':1})
                self.assertEqual(result['data'],[])
                self.assertNotIn(bait,json.dumps(result))
            finally:os.close(fd)

    def test_no_progress_counted_per_turn(self):
        with tempfile.TemporaryDirectory() as d:
            fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY); posts=[]
            def fake(method,url,key,body,timeout):
                if method=='GET':return {'data':[{'id':MODEL}]}
                posts.append(h.enc(body))
                n=len(posts)
                return {'model':MODEL,'choices':[{'index':0,'finish_reason':'tool_calls','message':{'role':'assistant','content':None,'tool_calls':[{'id':'c'+str(n),'type':'function','function':{'name':'grep','arguments':json.dumps({'query':'missing'+str(n)})}}]}}]}
            try:
                with self.assertRaises(h.Fail) as caught:h.run_session(arguments(d),client=fake,key='FAKE',root=fd,spec_text='task')
                self.assertEqual(caught.exception.code,'STALLED')
                self.assertEqual(len(posts),3)
            finally:os.close(fd)

    def test_fifo_config_fails_without_blocking(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)/'.config'/'gemini-web2api'; base.mkdir(parents=True)
            os.mkfifo(base/'config.json',0o600)
            start=time.monotonic()
            with self.assertRaises(h.Fail): h.load_key(d)
            self.assertLess(time.monotonic()-start,.5)

    def test_git_metadata_redirect_and_deletion(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            subprocess.run(['/usr/bin/git','init','-q',d],check=True)
            (root/'a.txt').write_text('hello\n')
            subprocess.run(['/usr/bin/git','-C',d,'add','a.txt'],check=True)
            subprocess.run(['/usr/bin/git','-C',d,'-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-qm','fixture'],check=True)
            fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
            try:
                (root/'a.txt').unlink()
                before=snapshot(root)
                self.assertEqual(h.git_status(fd,{'path':'.','offset':0,'limit':50})['data'][0]['y'],'D')
                self.assertEqual(snapshot(root),before)
                (root/'a.txt').write_text('hello\n')
                for name in ('commondir','objects/info/alternates'):
                    p=root/'.git'/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_text('../elsewhere')
                    with self.assertRaises(h.Fail): h.git_base(fd)
                    p.unlink()
                with (root/'.git'/'config').open('a') as f: f.write('\n[filter "bad"]\n process = /bin/sh\n')
                with self.assertRaises(h.Fail): h.git_base(fd)
            finally: os.close(fd)

    def test_malformed_envelopes_fail_before_batch(self):
        base={'model':MODEL,'choices':[{'index':0,'finish_reason':'tool_calls','message':{'role':'assistant','content':None,'tool_calls':[]}}]}
        for calls in ([],[{'id':'ok','type':'function','function':{'name':'read','arguments':'{}'}},{'id':'bad id','type':'function','function':{'name':'read','arguments':'{}'}}],
                      [{'id':str(i),'type':'function','function':{'name':'read','arguments':'{}'}} for i in range(5)]):
            item=json.loads(json.dumps(base)); item['choices'][0]['message']['tool_calls']=calls
            seen=set()
            with self.assertRaises(h.Fail): h.parse_choice(item,MODEL,seen)
            self.assertFalse(seen)

    def test_abort_has_no_plan_and_preserves_tree(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'root'; out=Path(d)/'output'; root.mkdir(); out.mkdir()
            (root/'a.txt').write_text('safe')
            fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
            before=snapshot(root)
            def fake(method,url,key,body,timeout):
                if method=='GET':return {'data':[{'id':MODEL}]}
                raise h.Fail('HTTP_ERROR',3)
            try:
                with self.assertRaises(h.Fail):h.run_session(arguments(root),client=fake,key='FAKE',root=fd,spec_text='task',publish=lambda text:(out/'plan.md').write_text(text))
                self.assertEqual(snapshot(root),before)
                self.assertEqual(list(out.iterdir()),[])
            finally:os.close(fd)

    def test_mountinfo_and_root_policy(self):
        self.assertEqual(list(h.mount_points(['1 0 8:1 / /tmp/a\\040b rw - ext4 x rw'])), ['/tmp/a b'])
        with self.assertRaises(h.Fail): list(h.mount_points(['malformed']))
        for p in ('/', str(Path.home()), str(Path(__file__).resolve().parents[1].parent)):
            with patch.object(h.pwd,'getpwuid',return_value=argparse.Namespace(pw_dir=str(Path.home()))),self.assertRaises(h.Fail): h.root_fd(p)

    def test_symlink_swap_100_and_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'root'; root.mkdir(); (root/'good.txt').write_text('safe')
            outside=Path(d)/'outside.txt'; outside.write_text('SENTINEL-OUTSIDE')
            fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
            before=snapshot(root)
            try:
                for i in range(100):
                    link=root/'link.txt'
                    link.symlink_to(outside if i%2 else root/'good.txt')
                    with self.assertRaises((h.Fail,OSError)): h.read_text(fd,'link.txt')
                    link.unlink()
                self.assertEqual(snapshot(root),before)
            finally: os.close(fd)

    def test_http_slow_drip_deadline(self):
        try:
            server=self.enterContext(socket.socket())
            server.bind(('127.0.0.1',0))
            server.listen(1)
        except PermissionError:
            # No loopback in some sandboxes. HTTPResponse still blocks on real reads.
            reader,writer=os.pipe()
            client=Mock()
            client.makefile.return_value=self.enterContext(os.fdopen(reader,'rb'))
            self.enterContext(patch.object(h.http.client.HTTPConnection,'connect',lambda c:setattr(c,'sock',client)))
            def output():
                return os.fdopen(writer,'wb',buffering=0)
        else:
            self.enterContext(patch.object(h,'PORT',server.getsockname()[1]))
            def output():
                with server.accept()[0] as conn:
                    conn.recv(4096)
                    return conn.makefile('wb',buffering=0)
        done=threading.Event()
        def serve():
            with output() as conn:
                conn.write(b'HTTP/1.1 200 OK\r\nContent-Length: 999\r\n\r\n')
                for _ in range(60):
                    if done.wait(.025): break
                    try: conn.write(b'x')
                    except OSError: break
        t=threading.Thread(target=serve,daemon=True);t.start()
        begun=time.monotonic()
        try:
            with h.absolute_alarm(begun+.15),self.assertRaises(h.Fail) as caught:
                h.request_json('GET','/v1/models','FAKE-KEY',timeout=1)
            self.assertEqual(caught.exception.code,'TIMEOUT')
            self.assertLess(time.monotonic()-begun,1)
        finally: done.set();t.join(1)

    def test_hung_git_group_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); fake=root/'fake-git'; marker=root/'child.pid'
            fake.write_text('#!/bin/sh\nsleep 30 &\necho $! > '+str(marker)+'\nwait\n')
            fake.chmod(0o700)
            fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
            real=subprocess.Popen
            def replace(argv,**kwargs): return real([str(fake)]+argv[1:],**kwargs)
            try:
                with patch.object(h,'git_base',return_value=d),patch.object(h.subprocess,'Popen',side_effect=replace),h.absolute_alarm(time.monotonic()+.2),self.assertRaises(h.Fail):
                    h.git_read(fd,['status'])
                self.assertTrue(marker.exists())
                pid=int(marker.read_text())
                time.sleep(.05)
                state=Path(f'/proc/{pid}/stat')
                try: self.assertEqual(state.read_text().split()[2],'Z')
                except (FileNotFoundError,ProcessLookupError): pass
            finally: os.close(fd)

    def test_retry_after_and_connect_classification(self):
        with tempfile.TemporaryDirectory() as d:
            fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY); attempts=[]
            def fake(method,url,key,body,timeout):
                if method=='GET': return {'data':[{'id':MODEL}]}
                attempts.append(1)
                raise h.Fail('HTTP_429',3,retry_after=11)
            try:
                with self.assertRaises(h.Fail): h.run_session(arguments(d),client=fake,key='FAKE',root=fd,spec_text='task')
                self.assertEqual(len(attempts),1)
                attempts.clear()
                def connect(method,url,key,body,timeout):
                    if method=='GET': return {'data':[{'id':MODEL}]}
                    attempts.append(1)
                    raise h.Fail('CONNECT_FAILED' if len(attempts)==1 else 'HTTP_ERROR',3)
                with patch.object(h.time,'sleep',return_value=None),self.assertRaises(h.Fail):
                    h.run_session(arguments(d),client=connect,key='FAKE',root=fd,spec_text='task')
                self.assertEqual(len(attempts),2)
            finally: os.close(fd)

    def test_numeric_retry_after_and_no_retry_after_send_error(self):
        with tempfile.TemporaryDirectory() as d:
            fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY); attempts=[]; waits=[]
            def fake(method,url,key,body,timeout):
                if method=='GET':return {'data':[{'id':MODEL}]}
                attempts.append(1)
                if len(attempts)==1: raise h.Fail('HTTP_503',3,retry_after=0.25)
                raise h.Fail('HTTP_ERROR',3)
            try:
                with patch.object(h.time,'sleep',side_effect=lambda n:waits.append(n)),self.assertRaises(h.Fail):
                    h.run_session(arguments(d),client=fake,key='FAKE',root=fd,spec_text='task')
                self.assertEqual(waits,[0.25]);self.assertEqual(len(attempts),2)
                attempts.clear()
                def after_send(method,url,key,body,timeout):
                    if method=='GET':return {'data':[{'id':MODEL}]}
                    attempts.append(1);raise h.Fail('HTTP_ERROR',3)
                with self.assertRaises(h.Fail):h.run_session(arguments(d),client=after_send,key='FAKE',root=fd,spec_text='task')
                self.assertEqual(len(attempts),1)
            finally:os.close(fd)

    def test_git_helper_is_rejected_without_execution(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); subprocess.run(['/usr/bin/git','init','-q',d],check=True)
            marker=root/'executed'; script=root/'helper.sh'
            script.write_text('#!/bin/sh\ntouch '+str(marker)+'\n');script.chmod(0o700)
            with (root/'.git'/'config').open('a') as f:f.write('\n[core]\n fsmonitor = '+str(script)+'\n')
            fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
            try:
                with self.assertRaises(h.Fail):h.git_read(fd,['status'])
                self.assertFalse(marker.exists())
            finally:os.close(fd)

    def test_final_sections(self):
        for text in ('# phase test', '# Plan\n## Triển khai\nx\n## Kiểm thử\ny', '# Plan\n## Triển khai\nx\n## Kiểm thử\ny\n## Nghiệm thu\n'):
            with self.subTest(text=text),self.assertRaises(h.Fail): h.valid_final(text)
        h.valid_final('# Plan\n## Triển khai\nx\n## Kiểm thử\ny\n## Nghiệm thu\nz')
