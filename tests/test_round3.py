import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from offline import fixture_tmp_owner
from test_review_regressions import fixture_umask

spec=importlib.util.spec_from_file_location('h3',Path(__file__).resolve().parents[1]/'harness.py')
h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)

class Round3(unittest.TestCase):
 def setUp(self):
  fixture_umask(self)
 def test_names_and_content(self):
  for name in ('.netrc.bak.txt','x.envproduction.txt','config2.json','user.config.jsonl.bak.txt','serviceAccounts.yaml'):
   with self.subTest(name=name),self.assertRaises(h.Fail):h.check_path(name,file=True)
  for text in ('{"api_keys":["FAKE-SECRET-123"]}','Bearer abc','password = "  FAKE-SECRET"'):
   with self.subTest(text=text),self.assertRaises(h.Fail):h.check_text(text)
 def test_short_read(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a.txt';p.write_text('safe\npassword = "FAKE-SECRET-123"\n')
   fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY); real=os.read
   try:
    with patch.object(h.os,'read',side_effect=lambda f,n:real(f,min(n,5))):
     with self.assertRaises(h.Fail):h.read_text(fd,'a.txt')
   finally:os.close(fd)
 def test_envelope_final_and_grep(self):
  model=h.MODELS[1]
  for idx in (None,False,0.0):
   obj={'model':model,'choices':[{'finish_reason':'stop','message':{'role':'assistant','content':'x'}}]}
   if idx is not None:obj['choices'][0]['index']=idx
   with self.assertRaises(h.Fail):h.parse_choice(obj,model,set())
  for final in ('# Plan\n## Phase test acceptance\nbody\n## Other\nbody','%s\n{"name":"read","arguments":{"path":"a.txt"}}'%('# Plan\n## Triển khai\na\n## Kiểm thử\nb\n## Nghiệm thu\nc')):
   with self.assertRaises(h.Fail):h.valid_final(final)
  with tempfile.TemporaryDirectory() as d:
   (Path(d)/'nested').mkdir();(Path(d)/'nested'/'.git').mkdir()
   fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY)
   try:
    with self.assertRaises(h.Fail) as caught:
     h.grep_text(fd,{"path":"nested","query":"x","case_sensitive":True,"offset":0,"limit":25})
    self.assertEqual(caught.exception.code,"DENIED")
   finally:os.close(fd)
 def test_home_fixture(self):
  with tempfile.TemporaryDirectory() as d, fixture_tmp_owner():
   base=Path(d)/'.config'/'gemini-web2api';base.mkdir(parents=True)
   (base/'config.json').write_text('{"api_keys":["FAKE-KEY-123"]}')
   (base/'config.json').chmod(0o600)
   with patch.object(h.pwd,'getpwuid',return_value=type('P',(),{'pw_dir':d})()):
    self.assertEqual(h.load_key(),'FAKE-KEY-123')

 def test_recursive_key_and_mount_table(self):
  bait='FAKE"KEY-123'
  with self.assertRaises(h.Fail):h.check_values({'data':[{'text':bait}]},bait)
  with self.assertRaises(h.Fail):list(h.mount_points([]))
  with self.assertRaises(h.Fail):h.check_mount_path('/tmp/tree',('/','/tmp'),True)
