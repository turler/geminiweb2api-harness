import unittest, tempfile, pathlib, os, importlib.util
s=importlib.util.spec_from_file_location('h',pathlib.Path(__file__).resolve().parents[1]/'harness.py'); h=importlib.util.module_from_spec(s);s.loader.exec_module(h)
class Policy(unittest.TestCase):
 def test_paths(self):
  for p in ('../x','a/../../x','/tmp/x','C:\\x','a//b','.env','X.COOKIE','config.json','a/*',
            'config','settings','config/config.json','config/credentials.json','config/.env.production',
            'config/private-key.pem','config2/a.ts','Config/a.ts','.config/a.ts','next.config.json.mjs',
            '.env.local','.env.production','.env.development','.env.example.local','.env.example.bak',
            '.envrc','.ENV.EXAMPLE','.env.example/a.txt','Dockerfile.staging','Dockerfile.secret'):
   with self.subTest(p=p),self.assertRaises(h.Fail): h.check_path(p,file=True)
  for p in ('scripts/check.mjs','scripts/check.cjs','next.config.mjs','next.config.cjs',
            'playwright.config.ts','config/env.ts','config/limits.ts','settings/limits.mjs',
            '.env.example','apps/web/.env.example','config/.env.example',
            'Dockerfile','Dockerfile.dev','Dockerfile.prod','apps/web/Dockerfile.prod'):
   with self.subTest(p=p): self.assertEqual(h.check_path(p,file=True),p)
  for d in ('config','settings','apps/web/config','apps/web/settings'):
   with self.subTest(d=d): self.assertEqual(h.check_path(d,allow_root=True,file=False),d)
  with self.assertRaises(h.Fail): h.check_path('.env.example',allow_root=True,file=False)
 def test_content(self):
  with self.assertRaises(h.Fail): h.check_text('api_key = "FAKE-SENTINEL-123456"')
 def test_hardlink(self):
  with tempfile.TemporaryDirectory() as d:
   r=os.open(d,os.O_RDONLY|os.O_DIRECTORY); p=pathlib.Path(d); (p/'a.txt').write_text('ok');os.link(p/'a.txt',p/'b.txt')
   with self.assertRaises(h.Fail): h.read_text(r,'a.txt')
   os.close(r)
 def test_publish_exclusive(self):
  with tempfile.TemporaryDirectory() as d:
   r=os.open(d,os.O_RDONLY|os.O_DIRECTORY);h.publish_plan(r,'x.md','# ok')
   with self.assertRaises(FileExistsError): h.publish_plan(r,'x.md','# bad')
   self.assertEqual((pathlib.Path(d)/'x.md').read_text(),'# ok');os.close(r)
