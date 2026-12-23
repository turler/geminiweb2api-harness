import json
from unittest.mock import patch
from offline import Offline,h,MODEL,FINAL,GOOD,CATALOG,choice,call,batch,tool

class Protocol(Offline):
    def test_mixed_batch_and_bad_args(self):
        for raw in ('{}','[]','{"path":{}}','{"path":"x","path":"y"}','{"path":"a.txt","x":1}',
                    '{"path":"a.txt","limit":-1}','{"path":"a.txt","start":true}','{"path":NaN}'):
            self.observe([batch(tool(),call('b','read',raw),tool('c','write'),tool('d','list')),GOOD],'DONE',2)
            a,b,c,d=self.results('a','b','c','d')
            self.assertTrue(a['ok'] and d['ok'])
            self.assertEqual([b['error']['code'],c['error']['code']],['BAD_ARGS','UNKNOWN_TOOL'])
            self.assertFalse(self.children)

    def test_invalid_envelope_before_execution(self):
        wrong=choice(text=FINAL)
        wrong['model']=h.MODELS[0]
        cases=[wrong,batch(tool(),tool('bad id')),batch(tool(),tool()),batch(*[tool(str(i)) for i in range(5)]),
               batch(call('a','read','x'*2049))]
        for value in (None,False,0.0,1):
            b=batch(tool())
            if value is None: del b['choices'][0]['index']
            else: b['choices'][0]['index']=value
            cases.append(b)
        for value in ({},[],False):
            b=choice(text=FINAL)
            b['choices'][0]['message']['tool_calls']=value
            cases.append(b)
        for b in cases:
            self.observe([b],'PROTOCOL',1)
            self.assertNotIn(self.tree/'a.txt',self.paths)
        for raw in (b'{"x":1,"x":2}',b'[[NaN]]',b'1e999',b'"\\ud800"',b'['*2000+b']'*2000):
            self.observe([raw],'BAD_JSON',1)
        self.observe([batch(tool()),batch(tool('b'),tool())],'PROTOCOL',2)
        self.assertEqual(self.paths.count(self.tree/'a.txt'),1)

    def test_repair_and_stall(self):
        for bad in ('','# Plan\n## Phase test acceptance\nx\n## Other\ny',
                    FINAL+'\n{"name":"read","arguments":{"path":"x.txt"}}'):
            self.observe([batch(tool()),choice(text=bad),choice(text=bad)],'INVALID_FINAL',3)
            self.assertEqual(self.paths.count(self.tree/'a.txt'),1)
        self.observe([batch(tool()),choice(text=''),GOOD],'DONE',3)
        self.observe([batch(tool(str(i))) for i in range(3)],'STALLED',3)
        self.assertEqual(self.results('0','1')[-1]['error']['code'],'REPEATED_CALL')
        self.observe([batch(tool(str(i),path='a.txt',limit=1+i%2)) for i in range(4)],'STALLED',4)
        p=self.tree/'s/s/s'
        p.mkdir(parents=True)
        (p/'note.txt').write_text('needle')
        self.observe([batch(tool()),*[batch(tool(str(i),'grep',query='needle',path=path))
                      for i,path in enumerate(('s/s/s','s/s','s','.'))]],'STALLED',5)
        self.observe([batch(tool(),*[tool(str(i),'grep',query=str(i)) for i in range(3)]),GOOD],'DONE',2)

    def test_turn_and_call_limits(self):
        (self.tree/'a.txt').write_text('a\n'*80)
        def page(i): return tool(str(i),path='a.txt',start=i+1,limit=1)
        turns=[batch(page(i)) for i in range(16)]
        self.observe(turns,'LIMIT',16)
        self.assertEqual(self.paths.count(self.tree/'a.txt'),15)
        self.assertEqual(self.bodies[-1]['messages'][-1]['content'],h.FINAL_PROMPT)
        groups=[batch(*[page(i+j) for j in range(4)]) for i in range(0,32,4)]
        self.observe(groups+[batch(page(33))],'LIMIT',9)
        self.assertEqual(self.paths.count(self.tree/'a.txt'),32)
        self.observe(groups[:-1]+[batch(page(28),page(29),page(30)),batch(page(31),page(32))],'LIMIT',9)
        self.assertEqual(self.paths.count(self.tree/'a.txt'),31)
        self.observe([batch(tool('a',path='../x'),tool('b',path='../y'))],'TOOL_ERRORS',1)
        self.observe([batch(tool(),*[tool(str(i),'write') for i in range(3)]),
                      batch(tool('4','fake'),tool('5','fake'))],'TOOL_ERRORS',2)

    def test_http_routes_retries_and_audit(self):
        for status,error in ((301,'HTTP_ERROR'),(400,'HTTP_ERROR'),(401,'AUTH_FAILED'),(403,'AUTH_FAILED'),(502,'HTTP_ERROR'),(429,'HTTP_429')):
            self.observe([(status,self.bait().encode(),'11')],error,1)
            self.assertEqual(self.events[-2]['status'],status)
            self.assertEqual(self.events[-1]['reason'],error)
        self.observe([],'MODEL_UNAVAILABLE',0,catalog=[{'data':[]}])
        waits=[]
        with patch.object(h.time,'sleep',side_effect=waits.append):
            self.observe([(503,b'error','0.25'),(503,b'error',None)],'HTTP_503',2)
            self.assertEqual(waits,[.25])
            self.observe([(429,b'x','1'),batch(tool()),(503,b'y','1')],'HTTP_503',3,
                         catalog=[(503,b'z','0'),CATALOG])
            self.assertEqual(waits,[.25,0,1])
            self.assertEqual(self.events[-1]['retries'],2)
        response=b'  '+h.enc(GOOD)+b'\n'
        self.observe([batch(tool('opaque'),tool('other','grep',query='hello',path='a.txt')), (503,b'error','0'),response],'DONE',3)
        self.assertEqual(self.requests,['GET','POST','POST','POST'])
        http=[e for e in self.events if e['event']=='http']
        self.assertEqual([e['turn'] for e in http],[0,1,2,2])
        self.assertEqual([e['attempt'] for e in http],[1,1,1,2])
        self.assertEqual(http[-1]['response_bytes'],len(response))
        self.assertEqual(http[-2]['response_bytes'],5)
        self.assertEqual(http[-1]['history'],5)
        self.assertEqual(http[-1]['response_model'],MODEL)
        end=self.events[-1]
        self.assertEqual(end['bytes'],sum(map(len,self.raw)))
        self.assertEqual((end['calls'],end['posts'],end['retries']),(2,3,1))
        self.assertIn('duration_ms',end)
        tools=[e for e in self.events if e['event']=='tool']
        self.assertEqual([e['args']['path'] for e in tools],['p1','p1'])
        self.assertEqual(tools[1]['args']['query'],'q1')
        self.assertTrue(all('duration_ms' in e and 'partial' in e for e in tools))
        for word in ('a.txt','hello','opaque','Kiểm thử'):
            self.assertNotIn(word,str(self.events))

    def test_deadlines_and_tool_result(self):
        clock=[0.]
        def late():
            clock[0]=119
            return 503,b'',None
        with patch.object(h.time,'monotonic',lambda:clock[0]),patch.object(h.time,'sleep') as sleep:
            self.observe([late],'TIMEOUT',1)
            sleep.assert_not_called()
            clock[0]=0
            def slow():
                clock[0]=10
                return CATALOG
            self.observe([],'TIMEOUT',0,catalog=[slow])
            clock[0]=0
            original=h.dispatch
            def dispatch(*a):
                if a[1]=='list': clock[0]+=5
                return original(*a)
            with patch.object(h,'dispatch',dispatch):
                self.observe([batch(tool(),tool('b','list')),GOOD],'DONE',2)
                self.assertEqual(self.results('a','b')[1]['error']['code'],'TOOL_TIMEOUT')

    def test_bytes_at_limits(self):
        for delta in (-1,0,1):
            raw=h.enc(GOOD)
            raw+=b' '*(262144+delta-len(raw))
            self.observe([batch(tool()),raw],'RESPONSE_LIMIT' if delta>0 else 'DONE',2)
            final=FINAL+'x'*(32768+delta-len(FINAL.encode()))
            if delta>0:
                with self.assertRaisesRegex(h.Fail,'INVALID_FINAL'): h.valid_final(final)
            else: h.valid_final(final)
            self.spec.write_text('s'*(24576+delta))
            if delta>0: self.observe([],'SPEC_INVALID',0,catalog=[])
            else: self.observe([batch(tool()),GOOD],'DONE',2)
            self.spec.write_text('task')
            (self.tree/'b.txt').write_text('y\n'+'x'*(524286+delta))
            self.observe([batch(tool(),tool('b',path='b.txt',limit=1)),GOOD],'DONE',2)
            self.assertEqual(self.results('a','b')[1]['ok'],delta<=0)
        self.observe([batch(tool()),GOOD],'DONE',2)
        n=len(self.raw[0])
        initial=self.raw[0]
        for delta in (-1,0,1):
            forced=json.loads(initial)
            forced['messages'].append(dict(role='user',content=h.FINAL_PROMPT))
            with patch.object(h,'POST_LIMIT',len(h.enc(forced))+delta):
                self.observe([] if delta<0 else [GOOD],'CONTEXT_LIMIT',int(delta>=0))
            with patch.object(h,'SESSION_BYTES',2*n+delta):
                self.observe([(503,b'','0')]+([] if delta<0 else [(503,b'','0')]),
                             'CONTEXT_LIMIT' if delta<0 else 'HTTP_503',1+int(delta>=0))

    def test_context_reservation(self):
        body={'messages':[]}
        big=dict(ok=True,data=[dict(line=1,text='a'*6000)],next=None,truncated=False)
        with patch.object(h,'POST_LIMIT',5120):
            for i in range(4):
                result=h.append_result(body,str(i),big,3-i)
                self.assertEqual(result['error']['code'],'CONTEXT_LIMIT')
                self.assertLessEqual(len(h.enc(body)),5120-(4-i)*1024)
        pages=[]
        for i in range(9):
            name='p'+str(i)+'.txt'
            (self.tree/name).write_text('1'*15400)
            pages.append(batch(tool(str(i),path=name)))
        self.observe(pages,'LIMIT',9)
        self.assertNotIn(self.tree/'p8.txt',self.paths)
        self.assertEqual(self.bodies[-1]['messages'][-1]['content'],h.FINAL_PROMPT)
        self.observe(pages[:7]+[batch(tool('a',path='p7.txt'),tool('b',path='p8.txt'),tool('c'),tool('d','list')),GOOD],'DONE',9)
        result=self.results(*map(str,range(7)),'a','b','c','d')
        self.assertEqual(result[-3]['error']['code'],'CONTEXT_LIMIT')

    def test_real_aggregate_ceiling(self):
        self.spec.write_text('s'*24576)
        calls=[]
        for i in range(12):
            p=self.tree/(str(i)+'.txt')
            p.write_text('1'*(15300 if i<6 else 1))
            calls.append(batch(tool(str(i),path=p.name)))
        self.observe(calls+[(503,b'','0')],'CONTEXT_LIMIT',13)
        self.assertGreater(sum(map(len,self.raw))+len(self.raw[-1]),1310720)

    def test_connect_failure_audit_and_routing(self):
        def hook(s):
            conn=h.http.client.HTTPConnection
            attempts=[]
            def connect(_):
                attempts.append(1)
                if len(attempts)==2: raise ConnectionRefusedError()
            s.enter_context(patch.object(conn,'connect',connect))
            s.enter_context(patch.object(h.time,'sleep',return_value=None))
        self.observe([batch(tool()),GOOD],'DONE',2,hook=hook)
        failed=[e for e in self.events if e.get('error')=='CONNECT_FAILED']
        self.assertEqual(len(failed),1)
        self.assertEqual(failed[0]['request_bytes'],0)
        self.assertEqual(self.events[-1]['posts'],2)
        self.assertEqual(self.events[-1]['bytes'],sum(map(len,self.raw)))

    def test_context_threshold_exact(self):
        self.observe([batch(tool()),GOOD],'DONE',2)
        normal=len(self.raw[1])
        for delta in (-1,0,1):
            with patch.object(h,'POST_LIMIT',normal+8192+delta):
                self.observe([batch(tool()),GOOD],'DONE',2)
                role=self.bodies[-1]['messages'][-1]['role']
                self.assertEqual(role,'user' if delta<0 else 'tool')

    def test_production_budget_edges(self):
        for delta in (-1,0,1):
            for sent,size in ((0,131072+delta),(1310720-100,100+delta)):
                if delta>0:
                    with self.assertRaisesRegex(h.Fail,'CONTEXT_LIMIT'): h.check_budget(sent,size)
                else: h.check_budget(sent,size)

    def test_eight_wire_combinations(self):
        for model in h.MODELS:
            for effort in h.EFFORTS:
                args=h.parse_args(['--worktree',str(self.tree),'--spec',str(self.spec),'--output',str(self.base/'x.md'),
                                   '--model',model,'--effort',effort])
                bodies=[]
                replies=iter([batch(tool()),GOOD])
                def client(method,url,key,body,timeout):
                    if method=='GET': return {'data':[{'id':model}]}
                    bodies.append(h.enc(body))
                    return dict(next(replies),model=model)
                self.assertEqual(h.run_session(args,client=client,key=self.key),FINAL)
                self.assertEqual(len(bodies),2)
                for raw in bodies:
                    request=json.loads(raw)
                    self.assertEqual((request['model'],request['reasoning_effort']),(model,effort))
                    self.assertFalse(request['stream'])
                    self.assertEqual(request['tool_choice'],'auto')
                    self.assertNotIn(self.key.encode(),raw)
