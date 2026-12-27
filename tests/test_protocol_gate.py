import json
from unittest.mock import patch
from offline import Offline,h,MODEL,FINAL,GOOD,CATALOG,choice,call,batch,tool

# The packed fallback turn answers with a call, so the original error stands.
LATE=batch(tool('late'))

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
        self.observe([wrong],'PROTOCOL',1)
        cases=[]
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
            self.observe([b,b,b],'PROTOCOL',3)
            self.assertNotIn(self.tree/'a.txt',self.paths)
        for raw in (b'{"x":1,"x":2}',b'[[NaN]]',b'1e999',b'"\\ud800"',b'['*2000+b']'*2000):
            self.observe([raw],'BAD_JSON',1)
        bad=batch(tool('b'),call('c','read!','{}'))
        self.observe([batch(tool()),bad,bad,bad,LATE],'PROTOCOL',5)
        self.assertEqual(self.paths.count(self.tree/'a.txt'),1)

    def test_normalized_envelopes_execute(self):
        for b,ran in ((batch(tool(),tool('bad id','list')),2),(batch(tool(),tool(name='list')),2),
                      (batch(*[tool(str(i),path='a.txt',limit=i+1) for i in range(5)]),5),
                      (batch(tool(),call('b','read','x'*4097)),2)):
            self.observe([b,GOOD],'DONE',2)
            sent=self.bodies[-1]['messages']
            ids=[c['id'] for c in sent[2]['tool_calls']]
            self.assertEqual((len(ids),len(set(ids))),(ran,ran))
            self.assertEqual([m['tool_call_id'] for m in sent[3:]],ids)

    def test_two_different_bad_finals_then_good(self):
        first,second=choice(text='draft one'),choice(text='draft two')
        self.observe([batch(tool()),first,second,GOOD],'DONE',4)
        history=self.bodies[-1]['messages']
        self.assertEqual([m['content'] for m in history if m['role']=='assistant' and m.get('content')],
                         ['draft one','draft two'])
        rejects=[e for e in self.events if e['event']=='invalid_final']
        self.assertEqual([(e['reason'],e['bytes']) for e in rejects],[('SECTIONS',9)]*2)
        self.observe([batch(tool()),first,second,choice(text='draft three')],'INVALID_FINAL',4)

    def test_blocked_draft_is_not_replayed(self):
        # Passes as bare text, but not once wrapped in the request body.
        self.observe([batch(tool()),choice(text='Xem nhãn token:'),GOOD],'DONE',3)
        self.assertEqual([m['role'] for m in self.bodies[-1]['messages']][-2:],['tool','user'])

    def test_final_without_evidence_gets_hint(self):
        self.observe([GOOD,batch(tool()),GOOD],'DONE',3)          # PLAN-neon-high5, turn 1
        self.assertIn('read',self.bodies[1]['messages'][-1]['content'])
        self.assertEqual([e['reason'] for e in self.events if e['event']=='invalid_final'],['EVIDENCE'])

    def test_bad_final_on_turn_16_is_repaired(self):
        (self.tree/'a.txt').write_text('a\n'*80)
        reads=[batch(tool(str(i),path='a.txt',start=i+1,limit=1)) for i in range(15)]
        diff=choice(text='diff --git a/a.txt b/a.txt\n--- a/a.txt\n+++ b/a.txt\n@@ -1 +1 @@\n-a\n+b\n')
        for mode,good in (('plan',GOOD),('implement',diff)):
            with self.subTest(mode=mode):
                self.observe([*reads,choice(text='draft'),good],'DONE',17,mode=mode)
        # Forced turns still never dispatch.
        self.observe([*reads,choice(text='draft'),batch(tool('z')),LATE],'LIMIT',18)

    def test_repair_and_stall(self):
        for bad in ('','# Plan\n## Phase test acceptance\nx\n## Other\ny',
                    FINAL+'\n{"name":"read","arguments":{"path":"x.txt"}}'):
            self.observe([batch(tool()),choice(text=bad),choice(text=bad)],'INVALID_FINAL',3)
            self.assertEqual(self.paths.count(self.tree/'a.txt'),1)
        self.observe([batch(tool()),choice(text=''),GOOD],'DONE',3)
        self.observe([*[batch(tool(str(i))) for i in range(3)],LATE],'STALLED',4)
        self.bodies.pop()  # the packed fallback request has no tool messages
        self.assertEqual(self.results('0','1')[-1]['error']['code'],'REPEATED_CALL')
        self.observe([*[batch(tool(str(i),path='a.txt',limit=1+i%2)) for i in range(4)],LATE],'STALLED',5)
        p=self.tree/'s/s/s'
        p.mkdir(parents=True)
        (p/'note.txt').write_text('needle')
        self.observe([batch(tool()),*[batch(tool(str(i),'grep',query='needle',path=path))
                      for i,path in enumerate(('s/s/s','s/s','s','.'))],LATE],'STALLED',6)
        self.observe([batch(tool(),*[tool(str(i),'grep',query=str(i)) for i in range(3)]),GOOD],'DONE',2)

    def test_turn_and_call_limits(self):
        (self.tree/'a.txt').write_text('a\n'*80)
        def page(i): return tool(str(i),path='a.txt',start=i+1,limit=1)
        turns=[batch(page(i)) for i in range(16)]
        self.observe(turns+[LATE],'LIMIT',17)
        self.assertEqual(self.paths.count(self.tree/'a.txt'),15)
        self.assertEqual(self.bodies[-2]['messages'][-1]['content'],h.FINAL_PROMPT)
        self.assertEqual(self.events[-1]['fallback'],'LIMIT')
        groups=[batch(*[page(i+j) for j in range(4)]) for i in range(0,32,4)]
        self.observe(groups+[batch(page(33)),LATE],'LIMIT',10)
        self.assertEqual(self.paths.count(self.tree/'a.txt'),32)
        self.observe(groups[:-1]+[batch(page(28),page(29),page(30)),batch(page(31),page(32)),GOOD],'DONE',10)
        self.assertEqual(self.paths.count(self.tree/'a.txt'),32)
        note,final=self.bodies[-1]['messages'][-2:]
        self.assertIn('1/2',note['content'])
        self.assertEqual(final['content'],h.FINAL_PROMPT)
        self.observe([batch(tool('a',path='../x'),tool('b',path='../y')),batch(tool('c')),GOOD],'DONE',3)
        self.observe([batch(tool(),*[tool(str(i),'write') for i in range(3)]),
                      batch(tool('4','fake'),tool('5','fake')),LATE],'TOOL_ERRORS',3)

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
            final=FINAL+'x'*(49152+delta-len(FINAL.encode()))
            if delta>0:
                with self.assertRaisesRegex(h.Fail,'INVALID_FINAL'): h.valid_final(final)
            else: h.valid_final(final)
            self.spec.write_text('s'*(32768+delta))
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
        self.observe(pages+[LATE],'LIMIT',10)
        self.assertNotIn(self.tree/'p8.txt',self.paths)
        self.assertEqual(self.bodies[-2]['messages'][-1]['content'],h.FINAL_PROMPT)
        self.observe(pages[:7]+[batch(tool('a',path='p7.txt'),tool('b',path='p8.txt'),tool('c'),tool('d','list')),GOOD],'DONE',9)
        result=self.results(*map(str,range(7)),'a','b','c','d')
        self.assertEqual(result[-3]['error']['code'],'CONTEXT_LIMIT')

    def test_real_aggregate_ceiling(self):
        # Largest spec, three big reads, then every repair turn until 2 MiB is spent.
        self.spec.write_text('s'*65536)
        calls=[]
        for i in range(15):
            p=self.tree/(str(i)+'.txt')
            p.write_text('1'*(15300 if i<3 else 1))
            calls.append(batch(tool(str(i),path=p.name)))
        bad=batch(tool('x'))
        bad['choices'][0]['index']=1
        self.observe(calls+[bad,bad,choice(text='')],'CONTEXT_LIMIT',18,mode='review')
        self.assertGreater(sum(map(len,self.raw))+len(self.raw[-1]),h.SESSION_BYTES)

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
            for sent,size in ((0,131072+delta),(h.SESSION_BYTES-100,100+delta)):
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

    def test_adaptive_pagination_returns_partial_page_with_cursor(self):
        # Reproduce articles.test.tsx near POST_LIMIT with Unicode and heavy JSON escaping.
        (self.tree/'articles.test.tsx').write_text(
            ''.join(f'test("bài viết \\"số {i:03d}\\" \\\\ kiểm thử", () => expect({i}).toBe({i}));\n'
                    for i in range(1, 180))
        )
        # Fill conversation near POST_LIMIT (~112 KiB) using clean reads, then read articles.test.tsx.
        fillers=[]
        for i in range(7):
            p=self.tree/f'fill{i}.txt'
            p.write_text('f'*15300)
            fillers.append(batch(tool(f'f{i}',path=p.name)))
        self.observe(fillers+[batch(tool('art',path='articles.test.tsx',start=1,limit=180),
                                    tool('small',path='a.txt'),
                                    tool('lst','list'),
                                    tool('grp','grep',path='a.txt',query='hello')),GOOD],'DONE',9)
        results=self.results(*[f'f{i}' for i in range(7)],'art','small','lst','grp')
        art,small,lst,grp=results[-4:]
        self.assertTrue(art['ok'],art)
        self.assertTrue(art['truncated'])
        self.assertGreater(len(art['data']),0)
        self.assertLess(len(art['data']),180)
        self.assertEqual(art['next'],{'start':1+len(art['data'])})
        self.assertEqual(art['data'][-1]['line'],len(art['data']))
        self.assertTrue(small['ok'] and lst['ok'] and grp['ok'])

        # Direct append_result test: respects SESSION_BYTES - sent as well as POST_LIMIT.
        body={'messages':[{'role':'user','content':'x'*1000}]}
        page=dict(ok=True,data=[dict(line=i,text='\\"Tiếng Việt\\" '*10) for i in range(10,30)],
                  truncated=False,next=None)
        with patch.object(h,'SESSION_BYTES',5000):
            trimmed=h.append_result(body,'c1',page,0,sent=1500,cursor='start',base=10)
        self.assertTrue(trimmed['ok'])
        self.assertTrue(trimmed['truncated'])
        self.assertGreater(len(trimmed['data']),0)
        self.assertLess(len(trimmed['data']),20)
        self.assertEqual(trimmed['next'],{'start':10+len(trimmed['data'])})
        self.assertLessEqual(len(h.enc(body)),5000-1500-1024)
