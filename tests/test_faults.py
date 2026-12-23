import json
import os
from pathlib import Path
import signal
import stat
from unittest.mock import patch
from offline import Offline,h,batch,tool,GOOD,FINAL

class Faults(Offline):
    def test_interrupt_link(self):
        original=os.link
        for sig in (signal.SIGINT,signal.SIGTERM):
            for linked in (False,True):
                def hook(s):
                    def link(*a,**kw):
                        if linked: original(*a,**kw)
                        os.kill(os.getpid(),sig)
                    s.enter_context(patch.object(os,'link',link))
                rc=self.observe([batch(tool()),GOOD],'INTERRUPTED',2,published=linked,hook=hook)
                self.assertEqual(rc,130)
                self.assertEqual(self.events[-1]['published'],linked)
                self.assertEqual(self.events[-2]['event'],'prepublish')
                self.assertEqual(self.tmps,[FINAL.encode()])

    def test_output_log_links_and_race(self):
        p=self.base/'other.md'
        for file in (p,Path(str(p)+'.jsonl')):
            file.symlink_to(self.base/'absent')
            self.observe([],'OUTPUT_EXISTS',0,catalog=[],pre=True,output=p)
            self.assertTrue(file.is_symlink())
            file.unlink()
        original=os.link
        def hook(s):
            def link(*a,**kw):
                p.write_text('rival')
                return original(*a,**kw)
            s.enter_context(patch.object(os,'link',link))
        self.observe([batch(tool()),GOOD],'IO_ERROR',2,output=p,hook=hook)
        self.assertEqual(p.read_text(),'rival')
        self.assertFalse(self.events[-1]['published'])

    def test_io_errors_before_after_publish(self):
        sync,close,log=os.fsync,os.close,h.log_event
        for fault in ('log','tmp','directory','close','end'):
            def hook(s):
                def fsync(fd):
                    p=Path(os.readlink('/proc/self/fd/'+str(fd)))
                    if fault=='tmp' and p.suffix=='.tmp' or fault=='directory' and p==self.out:
                        raise OSError('full')
                    sync(fd)
                def event(f,kind,**kw):
                    if (fault,kind) in (('log','prepublish'),('end','end')): raise OSError('full')
                    log(f,kind,**kw)
                def closing(fd):
                    p=Path(os.readlink('/proc/self/fd/'+str(fd)))
                    close(fd)
                    if fault=='close' and p==self.out and self.plan.exists(): raise OSError('close')
                s.enter_context(patch.object(os,'fsync',fsync))
                s.enter_context(patch.object(h,'log_event',event))
                s.enter_context(patch.object(os,'close',closing))
            linked=fault in ('directory','close','end')
            self.observe([batch(tool()),GOOD],'IO_ERROR',2,published=linked,hook=hook)
            if fault!='end': self.assertEqual(self.events[-1]['published'],linked)

    def test_scan_caps_nul_depth_and_many_hits(self):
        for i in range(1001): (self.tree/f'{i:04}.txt').write_bytes(b'\0')
        reads=[]
        actual=os.read
        def watch(fd,n):
            if n==1: reads.append(fd)
            return actual(fd,n)
        with patch.object(os,'read',watch):
            self.observe([batch(tool(),tool('b','grep',query='x')),GOOD],'DONE',2)
        self.assertEqual(len(reads),1000)
        self.assertEqual(self.results('a','b')[1]['error']['code'],'SCAN_LIMIT')
        (self.tree/'small').mkdir()
        (self.tree/'small/bin.txt').write_bytes(b'x\0')
        (self.tree/'small/hits.txt').write_text('x\n'*200000)
        self.observe([batch(tool(),tool('b','grep',path='small',query='x',offset=500)),GOOD],'DONE',2)
        result=self.results('a','b')[1]
        self.assertTrue(result['partial'])
        self.assertEqual(result['next'],{'offset':525})
        (self.tree/('s/'*21)).mkdir(parents=True)
        self.observe([batch(tool(),tool('b','grep',query='none')),GOOD],'DONE',2)
        self.assertEqual(self.results('a','b')[1]['error']['code'],'SCAN_LIMIT')
        self.commit()
        self.observe([batch(tool(),tool('b','git_status')),GOOD],'DONE',2)
        self.assertEqual(self.results('a','b')[1]['error']['code'],'SCAN_LIMIT')

    def test_file_byte_entry_caps_and_cursor(self):
        scan=h.Scan()
        for i in range(10000): scan.entry()
        with self.assertRaisesRegex(h.Fail,'SCAN_LIMIT'): scan.entry()
        scan.file(16777216)
        with self.assertRaisesRegex(h.Fail,'SCAN_LIMIT'): scan.file(1)
        file=self.tree/'a.txt'
        file.write_text(('a'*1700+'\n')*25)
        root=os.open(self.tree,os.O_DIRECTORY)
        self.addCleanup(os.close,root)
        start=1
        numbers=[]
        while True:
            result=h.read_lines(root,dict(path='a.txt',start=start,limit=200))
            self.assertLessEqual(len(h.enc(result)),16384)
            numbers.extend(row['line'] for row in result['data'])
            if not result['next']: break
            start=result['next']['start']
        self.assertEqual(numbers,list(range(1,26)))
        file.write_text('ok\n'+'a'*17000)
        self.observe([batch(tool(path='a.txt',limit=1),tool('b',path='a.txt',start=2)),GOOD],'DONE',2)
        self.assertEqual(self.results('a','b')[1]['error'],dict(code='LINE_TOO_LONG',line=2))
