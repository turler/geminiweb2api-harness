import argparse
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('h', Path(__file__).resolve().parents[1] / 'harness.py')
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)
MODEL = h.MODELS[1]

def args(root):
    return argparse.Namespace(model=MODEL, effort='high', worktree=str(root), spec='', output='')

def choice(calls=None, text=None):
    if calls is not None:
        return {'model': MODEL, 'choices': [{'index': 0, 'finish_reason': 'tool_calls', 'message': {'role': 'assistant', 'content': None, 'tool_calls': calls}}]}
    return {'model': MODEL, 'choices': [{'index': 0, 'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': text}}]}

def call(cid, name, raw):
    return {'id': cid, 'type': 'function', 'function': {'name': name, 'arguments': raw}}

def fixture_umask(case):
    # The harness refuses group-writable config and output directories. Fixtures
    # must not inherit that bit from the caller's umask (0002 on Ubuntu logins).
    case.addCleanup(os.umask,os.umask(0o022))

class ReviewRegressions(unittest.TestCase):
    def setUp(self):
        fixture_umask(self)
    def test_b1_output_alias(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'root'; root.mkdir(); (root/'sub').mkdir(); (Path(d)/'alias').symlink_to(root)
            fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
            with self.assertRaises((h.Fail,OSError)):
                h.output_dir(str(Path(d)/'alias'/'sub'/'x.md'),str(root),'',fd)
            os.close(fd)
            self.assertFalse((root/'sub'/'x.md.jsonl').exists())
    def test_b2_nested_and_hardlink_listing(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'nested').mkdir(); (root/'nested'/'.git').mkdir(); (root/'nested'/'a.txt').write_text('bait')
            (root/'a.txt').write_text('ok'); os.link(root/'a.txt',root/'b.txt')
            fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY)
            self.assertNotIn('nested',[x['path'] for x in h.list_entries(fd,{'path':'.','offset':0,'limit':80})['data']])
            self.assertNotIn('b.txt',[x['path'] for x in h.list_entries(fd,{'path':'.','offset':0,'limit':80})['data']])
            with self.assertRaises(h.Fail): h.read_text(fd,'nested/a.txt')
            os.close(fd)
    def test_b3_names_and_spec(self):
        for name in ('credentials.json','secrets.json','authToken.txt','user.config.yaml','configProd.json','foo.envrc.txt','a\x7fb.txt'):
            with self.subTest(name=name),self.assertRaises(h.Fail): h.check_path(name,file=True)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'secret.md';p.write_text('harmless')
            with self.assertRaises(h.Fail): h.read_spec(str(p))
    def test_b4_literals(self):
        for value in ('{"password":"SENTINEL-12345"}', 'password = "abc"', 'token: xyz', 'ghp_ABCDEFGHIJKLMNOP'):
            with self.subTest(value=value),self.assertRaises(h.Fail): h.check_text(value)
        h.check_text('token = os.getenv("EXAMPLE")')
    def test_b5_history_and_key(self):
        with tempfile.TemporaryDirectory() as d:
            fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY); bodies=[]; bait='SENTINEL-FAKE-KEY-123'
            def fake(method,url,key,body,timeout):
                if method=='GET': return {'data':[{'id':MODEL}]}
                bodies.append(json.dumps(body))
                return choice([call('c1','read',json.dumps({'path':bait+'.txt'}))])
            with self.assertRaises(h.Fail) as caught: h.run_session(args(d),client=fake,key=bait,root=fd,spec_text='task')
            self.assertEqual(caught.exception.code,'SENSITIVE_DATA');self.assertEqual(len(bodies),1)
            self.assertNotIn(bait,bodies[0]);os.close(fd)
    def test_b6_git_object_link(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); (p/'.git').mkdir();(p/'outside').mkdir();(p/'.git'/'objects').symlink_to(p/'outside')
            fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY)
            with self.assertRaises(h.Fail): h.git_base(fd)
            os.close(fd)
    def test_h6_link_callback_before_fsync(self):
        with tempfile.TemporaryDirectory() as d:
            fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY); linked=[]
            real=h.os.fsync
            def fsync(x):
                if x==fd: raise OSError('injected')
                return real(x)
            with patch.object(h.os,'fsync',side_effect=fsync),self.assertRaises(OSError):
                h.publish_plan(fd,'plan.md','# Plan',on_link=lambda:linked.append(True))
            self.assertEqual(linked,[True]);self.assertTrue((Path(d)/'plan.md').exists());os.close(fd)
    def test_h7_envelope(self):
        for bad in ({'model':MODEL,'choices':[None]}, {'model':MODEL,'choices':[{'index':1,'finish_reason':'stop','message':{'role':'assistant','content':'x'}}]}):
            with self.assertRaises(h.Fail): h.parse_choice(bad,MODEL,set())
    def test_h7_missing_file_returns_result(self):
        with tempfile.TemporaryDirectory() as d:
            fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY); bodies=[]
            def fake(method,url,key,body,timeout):
                if method=='GET': return {'data':[{'id':MODEL}]}
                bodies.append(json.loads(json.dumps(body)))
                if len(bodies)==1:return choice([call('c1','read','{"path":"missing.txt"}')])
                raise h.Fail('STOP')
            with self.assertRaises(h.Fail):h.run_session(args(d),client=fake,key='fake',root=fd,spec_text='task')
            self.assertEqual(bodies[1]['messages'][-1]['tool_call_id'],'c1')
            self.assertEqual(json.loads(bodies[1]['messages'][-1]['content'])['error']['code'],'NOT_FOUND');os.close(fd)
    def test_m1_cursor(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'a.txt').write_text('a\nb\nc\n');fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY)
            first=h.read_lines(fd,{'path':'a.txt','start':1,'limit':1})
            self.assertEqual(first['next']['start'],2)
            second=h.read_lines(fd,{'path':'a.txt','start':2,'limit':1})
            self.assertEqual(second['data'][0]['text'],'b');os.close(fd)
    def test_h1_home_env_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            fake=Path(d); config=fake/'.config'/'gemini-web2api'; config.mkdir(parents=True)
            (config/'config.json').write_text('{"api_keys":["FAKE-ENV-KEY"]}')
            os.chmod(config/'config.json',0o600)
            with patch.dict(os.environ,{'HOME':d}), patch.object(h.pwd,'getpwuid',return_value=argparse.Namespace(pw_dir=d+'/absent')):
                with self.assertRaises(h.Fail): h.load_key()
    def test_h3_flat_scan_limit(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(1001): (Path(d)/f'f{i:04}.txt').write_text('x')
            fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY)
            with self.assertRaises(h.Fail) as caught:
                h.grep_text(fd,{'path':'.','query':'x','case_sensitive':True,'offset':0,'limit':25})
            self.assertEqual(caught.exception.code,'SCAN_LIMIT');os.close(fd)
    def test_h4_retry_counts_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY); attempts=[]
            def fake(method,url,key,body,timeout):
                if method=='GET':return {'data':[{'id':MODEL}]}
                attempts.append(json.dumps(body).encode())
                raise h.Fail('HTTP_503',3)
            with patch.object(h.time,'sleep',return_value=None):
                with self.assertRaises(h.Fail):h.run_session(args(d),client=fake,key='fake',root=fd,spec_text='task')
            self.assertEqual(len(attempts),2);os.close(fd)
    def test_h2_deadline_before_publish(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'a.txt').write_text('ok');fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY)
            count=[];published=[]; clock=[0]
            def fake(method,url,key,body,timeout):
                if method=='GET':return {'data':[{'id':MODEL}]}
                count.append(1)
                if len(count)==1:return choice([call('c1','read','{"path":"a.txt"}')])
                clock[0]=901
                return choice(text='# Plan\n## Triển khai\nĐọc a.txt.\n## Kiểm thử\nChạy test.\n## Nghiệm thu\nĐạt.')
            with patch.object(h.time,'monotonic',side_effect=lambda:clock[0]):
                with self.assertRaises(h.Fail) as failure:
                    h.run_session(args(d),client=fake,key='fake',root=fd,spec_text='task',publish=lambda text:published.append(text),deadline=900)
            self.assertEqual(failure.exception.code,'TIMEOUT')
            self.assertEqual(len(count),2)
            self.assertFalse(published);os.close(fd)
    def test_h5_mode_change(self):
        import subprocess
        self.enterContext(patch.dict(os.environ,HOME=self.enterContext(tempfile.TemporaryDirectory()),
                                      GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null'))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); subprocess.run(['git','init','-q',d],check=True,stdout=subprocess.DEVNULL)
            (p/'a.txt').write_text('ok\n')
            subprocess.run(['git','-C',d,'add','a.txt'],check=True)
            subprocess.run(['git','-C',d,'-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-qm','fixture'],check=True)
            (p/'a.txt').chmod(0o755)
            fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY)
            status=h.git_status(fd,{'path':'.','offset':0,'limit':50})
            self.assertEqual(status['data'][0]['y'],'M');os.close(fd)
