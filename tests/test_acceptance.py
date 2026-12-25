import unittest, tempfile, pathlib, os, argparse, importlib.util, json
s=importlib.util.spec_from_file_location('h',pathlib.Path(__file__).resolve().parents[1]/'harness.py');h=importlib.util.module_from_spec(s);s.loader.exec_module(h)
class Acceptance(unittest.TestCase):
 def test_secret_never_enters_fake_body(self):
  with tempfile.TemporaryDirectory() as d:
   bait='FAKE-SENTINEL-ONLY-ACCEPTANCE-938271';(pathlib.Path(d)/'a.txt').write_text('password = "'+bait+'"')
   root=os.open(d,os.O_RDONLY|os.O_DIRECTORY); bodies=[]
   def fake(method,url,key,body,timeout):
    if method=='GET':return {'data':[{'id':h.MODELS[1]}]}
    bodies.append(json.dumps(body));return {'model':h.MODELS[1],'choices':[{'index':0,'finish_reason':'tool_calls','message':{'role':'assistant','tool_calls':[{'id':'c'+str(len(bodies)),'type':'function','function':{'name':'read','arguments':'{"path":"a.txt"}'}}]}}]}
   a=argparse.Namespace(model=h.MODELS[1],effort='high',worktree=d,spec='',output='')
   with self.assertRaises(h.Fail) as failure:h.run_session(a,client=fake,key='FAKE-KEY-ONLY',root=root,spec_text='task')
   self.assertEqual(failure.exception.code,'STALLED')
   self.assertEqual(len(bodies),3)
   last=json.loads(bodies[1])['messages'][-1]
   self.assertEqual(last['tool_call_id'],'c1')
   self.assertEqual(json.loads(last['content'])['error']['code'],'DENIED')
   self.assertNotIn(bait,''.join(bodies));os.close(root)
 def test_outside_and_fake_tool(self):
  with self.assertRaises(h.Fail):h.validate_args('read','{"path":"../x"}')
  with self.assertRaises(h.Fail):h.validate_args('write','{}')
