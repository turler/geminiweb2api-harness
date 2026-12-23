import unittest, tempfile, pathlib, os, importlib.util
s=importlib.util.spec_from_file_location('h',pathlib.Path(__file__).resolve().parents[1]/'harness.py'); h=importlib.util.module_from_spec(s);s.loader.exec_module(h)
class Tools(unittest.TestCase):
 def test_read_grep_list(self):
  with tempfile.TemporaryDirectory() as d:
   (pathlib.Path(d)/'a.txt').write_text('xin chào\nemoji 😀\n'); r=os.open(d,os.O_RDONLY|os.O_DIRECTORY)
   self.assertEqual(h.read_lines(r,{'path':'a.txt','start':2,'limit':1})['data'][0]['line'],2)
   self.assertEqual(len(h.grep_text(r,{'path':'.','query':'emoji','case_sensitive':True,'offset':0,'limit':2})['data']),1)
   self.assertEqual(h.list_entries(r,{'path':'.','offset':0,'limit':5})['data'][0]['path'],'a.txt');os.close(r)
 def test_bad_args(self):
  for x in ('{"path":"a.txt","limit":true}','{"path":"a.txt","other":1}','{"path":"a.txt","limit":0}','{"path":"a.txt","path":"b.txt"}'):
   with self.assertRaises(h.Fail): h.validate_args('read',x)
