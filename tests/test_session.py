import unittest, tempfile, pathlib, os, argparse, importlib.util
s=importlib.util.spec_from_file_location('h',pathlib.Path(__file__).resolve().parents[1]/'harness.py'); h=importlib.util.module_from_spec(s);s.loader.exec_module(h)
class Session(unittest.TestCase):
 def test_fake_roundtrip(self):
  with tempfile.TemporaryDirectory() as d:
   (pathlib.Path(d)/'a.txt').write_text('hello');r=os.open(d,os.O_RDONLY|os.O_DIRECTORY); bodies=[]
   def fake(method,url,key,body,timeout):
    if method=='GET': return {'data':[{'id':h.MODELS[1]}]}
    bodies.append(h.decode(h.enc(body)))
    if len(bodies)==1:return {'model':h.MODELS[1],'choices':[{'index':0,'finish_reason':'tool_calls','message':{'role':'assistant','tool_calls':[{'id':'c1','type':'function','function':{'name':'read','arguments':'{"path":"a.txt"}'}}]}}]}
    return {'model':h.MODELS[1],'choices':[{'index':0,'finish_reason':'stop','message':{'role':'assistant','content':'# Plan\n## Triển khai\nĐọc a.txt.\n## Kiểm thử\nChạy test.\n## Nghiệm thu\nTest pass.'}}]}
   a=argparse.Namespace(model=h.MODELS[1],effort='none',worktree=d,spec='',output='');out=h.run_session(a,client=fake,key='FAKE-KEY',root=r,spec_text='task')
   self.assertIn('# Plan',out);self.assertEqual(bodies[1]['messages'][-1]['tool_call_id'],'c1');os.close(r)
 def test_duplicate_id(self):
  c={'id':'x','type':'function','function':{'name':'read','arguments':'{}'}}
  calls=h.parse_choice({'model':h.MODELS[1],'choices':[{'index':0,'finish_reason':'tool_calls','message':{'role':'assistant','tool_calls':[c,c]}}]},h.MODELS[1],set())[2]
  self.assertNotEqual(calls[0]['id'],calls[1]['id'])
