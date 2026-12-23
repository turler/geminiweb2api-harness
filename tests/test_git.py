import unittest, tempfile, pathlib, os, subprocess, importlib.util
s=importlib.util.spec_from_file_location('h',pathlib.Path(__file__).resolve().parents[1]/'harness.py'); h=importlib.util.module_from_spec(s);s.loader.exec_module(h)
class Git(unittest.TestCase):
 def test_unavailable(self):
  with tempfile.TemporaryDirectory() as d:
   r=os.open(d,os.O_RDONLY|os.O_DIRECTORY)
   with self.assertRaises(h.Fail): h.git_maps(r)
   os.close(r)
