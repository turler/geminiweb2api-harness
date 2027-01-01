import importlib.util, pathlib, tempfile, os, json, unittest
from test_review_regressions import fixture_umask
spec=importlib.util.spec_from_file_location('h',pathlib.Path(__file__).resolve().parents[1]/'harness.py'); h=importlib.util.module_from_spec(spec); spec.loader.exec_module(h)
class Client(unittest.TestCase):
 def setUp(self):
  fixture_umask(self)
 def test_matrix(self):
  for m in h.MODELS:
   for e in h.EFFORTS:
    a=h.parse_args(['--worktree','w','--spec','s','--output','o','--model',m,'--effort',e]); self.assertEqual((a.model,a.effort),(m,e))
 def test_missing_key(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(h.Fail): h.load_key(d)
 def test_model(self):
  h.check_model({'data':[{'id':h.MODELS[1]}]},h.MODELS[1])
  with self.assertRaises(h.Fail): h.check_model({'data':[]},h.MODELS[1])
 def test_duplicate_json(self):
  with self.assertRaises(h.Fail): h.decode(b'{"a":1,"a":2}')
 def test_route(self):
  with self.assertRaises(h.Fail): h.request_json('GET','/other','fake')
