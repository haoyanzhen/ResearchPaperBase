"""Real Chromium + HTTP loopback + persisted isolated joint Project and 27B."""
import json, logging, re, sys, threading, time
from pathlib import Path
from urllib.parse import urlsplit
import uvicorn
from playwright.sync_api import sync_playwright, expect
from pypdf import PdfReader

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'joint-20261126'))
from run import rt,local
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.research_worker import ResearchWorker

out=HERE/sys.argv[1]
out.mkdir(exist_ok=False)
rt.OUT=out
rt.configure_budget()
from refresh_capacity_proof import main as refresh
from vllm_capacity import EvaluatedResearchProvider
read=lambda p:json.loads(p.read_text())
def save(name,data):
    (out/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
refresh()
release=read(HERE.parent/'joint-20261126/readback.json')
logging.getLogger('pypdf').setLevel(logging.ERROR)
paper=HERE.parent/'blind-20261121/sources/flare.pdf'
pages=[(n,t+'\n') for n,p in enumerate(PdfReader(paper).pages,1) if (t:=p.extract_text()).strip()]
source=''.join(t for _,t in pages)
import hashlib
pinned=read(HERE.parent/'joint-20261126/membership-audit.json')['papers']['flare']
assert hashlib.sha256(source.encode()).hexdigest()==pinned['text_sha256']
questions=[
    '比邻星超级耀发峰值期间，Evryscope 两分钟积分测得的平均通量是宁静时期的多少倍？',
    '你刚才说的是两分钟平均值。对同一次耀发，如果改用人眼的时间尺度，论文估计是多少倍，用什么方法得到？',
    '继续刚才那次耀发：HARPS 光谱在峰值后多久取得，单次曝光持续多久？']
with rt.environment() as (api,root,app,state,http):
    assert state['project_id']==release['project'] and api.get(root)['default_knowledge_version_id']==release['version']
    files=local/'knowledge-files'
    app.state.research_store.files=ImmutableFileStore(files)
    worker=ResearchWorker(app.state.research_store,files,rt.embedding_factory,EvaluatedResearchProvider(http))
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=8765,lifespan='off',log_level='error',access_log=False))
    thread=threading.Thread(target=server.run,daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started: break
            if not thread.is_alive(): raise RuntimeError('HTTP server did not bind')
            time.sleep(.05)
        assert server.started
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            context=browser.new_context(viewport={'width':1440,'height':980})
            page=context.new_page()
            def observe(p):
                p.on('pageerror',lambda e:errors.append(str(e)))
            errors=[]
            observe(page)
            url='http://127.0.0.1:8765/workspace?project='+state['project_id']
            title='比邻星耀发测光与光谱 · '+sys.argv[1]
            notes={'version':release['version'],'browser':browser.version,'turns':[]}
            def citation(row,number,idx):
                b=row.get_by_role('button',name=f'查看引用 [{number}]',exact=True).first
                with page.expect_response(lambda r:'/evidence/' in r.url and r.request.method=='GET') as event:
                    b.click()
                data=event.value.json()['data']
                panel=page.get_by_role('complementary',name='引用定位')
                expect(panel.locator('blockquote')).to_have_text(data['excerpt'],use_inner_text=False)
                expect(panel.get_by_text('定位已核验',exact=False)).to_be_visible()
                expect(panel.get_by_text(re.compile(r'原版本论文：.*(Proxima|Flare)',re.I))).to_be_visible()
                a,b=data['locator']['start_offset'],data['locator']['end_offset']
                assert data['knowledge_version_id']==release['version'] and data['target']['text_revision_id']==pinned['text_revision'] and data['resolution']['integrity']=='verified'
                assert panel.locator('blockquote').text_content()==source[a:b]==data['excerpt']
                physical=next(n for j,(n,t) in enumerate(pages) if sum(len(x) for _,x in pages[:j])<=a<b<=sum(len(x) for _,x in pages[:j+1]))
                if number==1: panel.screenshot(path=out/f'citation-{idx}.png')
                panel.get_by_role('button',name='关闭引用').click()
                return dict(id=data['id'],marker=number,page=physical,start=a,end=b,quote=data['excerpt'])
            try:
                page.goto(url.split('?')[0],wait_until='networkidle')
                credentials=read(local/'account.local.json')
                page.get_by_label('用户名或邮箱').fill(credentials['username'])
                page.get_by_label('密码',exact=True).fill(credentials['password'])
                page.get_by_role('button',name='登录账号').click()
                page.locator(f'a[href="/workspace?project={state['project_id']}"]').first.click()
                page.get_by_label('研究会话标题').fill(title)
                with page.expect_response(lambda r:r.url.endswith('/research-sessions') and r.request.method=='POST') as created:
                    page.get_by_role('button',name='创建研究会话').click()
                sid=created.value.json()['data']['id']
                notes['session']=sid
                for idx,q in enumerate(questions,1):
                    if idx==3:
                        page.close()
                        page=context.new_page()
                        observe(page)
                        page.goto(url)
                        expect(page.get_by_role('article',name='当前研究会话').get_by_role('heading',name=title)).to_be_visible()
                        turns=page.get_by_role('article',name='研究轮次')
                        expect(turns).to_have_count(2)
                        for i,old in enumerate(notes['turns']):
                            expect(turns.nth(i).get_by_text(old['question'],exact=True)).to_be_visible()
                            assert turns.nth(i).get_by_role('region',name='研究回复').locator('p').first.inner_text()==old['answer']
                            assert citation(turns.nth(i),1,'reopen-'+str(i))==old['references'][0]
                        notes['reopen_verified']=True
                    select=page.get_by_label('本轮模型')
                    opt=select.locator('option').filter(has_text=re.compile('27B',re.I))
                    opt.first.wait_for(state='attached')
                    value=opt.first.get_attribute('value')
                    assert json.loads(value)==state['selection']
                    select.select_option(value)
                    page.get_by_label('研究问题',exact=True).fill(q)
                    with page.expect_response(lambda r:r.url.endswith('/messages') and r.request.method=='POST') as sent:
                        page.get_by_role('button',name='发送问题').click()
                    ack=sent.value.json()['data']
                    assert worker.run_once()
                    attempt=api.get(root+'/research-sessions/'+sid+'/attempts/'+ack['attempt_id'])
                    assert attempt['status']=='succeeded', (attempt['status'],attempt.get('error'))
                    row=page.get_by_role('article',name='研究轮次').nth(idx-1)
                    reply=row.get_by_role('region',name='研究回复')
                    expect(reply.get_by_role('button',name=re.compile('查看引用')).first).to_be_visible(timeout=20000)
                    answer=reply.locator('p').first.inner_text()
                    assert answer==attempt['accepted_text'] and attempt['task']['knowledge_version_id']==release['version']
                    refs=[citation(row,n,idx) for n in dict.fromkeys(map(int,re.findall(r'\[(\d+)\]',answer)))]
                    notes['turns'].append(dict(question=q,answer=answer,attempt=ack['attempt_id'],references=refs))
                    save('observations.json',notes)
                    print('turn',idx,answer,flush=True)
                    if idx<3:
                        row.locator('summary').click()
                        row.get_by_label('问题分类',exact=True).select_option('public')
                        row.get_by_label('分类依据').fill('本轮测试提问仅涉及已公开发表的天文论文。')
                        row.get_by_role('button',name='确认问题分类').click()
                        expect(row.locator('summary')).to_have_text(re.compile('已确认公开'))
                assert not errors, errors
                page.get_by_role('region',name='研究对话').screenshot(path=out/'conversation.png')
                notes['page_errors']=errors
                save('observations.json',notes)
            except Exception:
                print('Browser state:',page.locator('body').inner_text()[-3200:],flush=True)
                page.screenshot(path=out/'failure.png')
                raise
            finally:
                browser.close()
    finally:
        server.should_exit=True
        thread.join(8)
