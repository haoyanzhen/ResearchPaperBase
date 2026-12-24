import sys,json,base64,subprocess as sp,time,os,re,secrets
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
z=Path(__file__).resolve().parent
v=z.parent/'review30'
r=z.parent/'replay31'
read=lambda p:json.loads(p.read_bytes())
s=read(v/'ids.json')
out=z/sys.argv[1]
external=True
source=z/sys.argv[2]
assert source.name in ['local','local2','flash','flash2']
port=int(sys.argv[3])
origin=f'http://127.0.0.1:{port}'
root='/home/hyz/.local/share/rpb-member-1212'
sock=root+'/private/test35-'+secrets.token_hex(10)+'.sock'
orig=read(v/'original-outline.json')
orig.pop('confirmations',None)
proto=(z.parent/'linux16/restore.py').read_text()
code=proto.split('   from rpb.adapters.knowledge_tables import versions')[0].replace('http://127.0.0.1:18975',origin)
setup=(r/'experiment.py').read_text().split('    conn.execute(runs.update()')[0]
code+=f'  original={orig!r};external={external};sock=Path({sock!r})\n'
code+='\n'.join('  '+line for line in (setup+(z/'service.py').read_text()).splitlines())+'\n'
code+='  engine.dispose()\n finally:\n'+proto.split('  engine.dispose()\n finally:\n')[-1]
compile(code,'isolated','exec')
cmd=(r/'replay.py').read_text().split('cmd="""')[1].split('"""')[0].replace('f08226aeb9d87c4dbecc3e0f08628b905f39c21b1ff118caf8cab27b87e9b566','f8d3e69a6e1ec32eaf4860b319cfea568914d889b275a601930c0195dd4fcfc7').replace('python -u - after30', '''python -u -c 'import base64;exec(base64.b64decode(input()))' after30''')
ssh='ssh -o BatchMode=yes -o PreferredAuthentications=publickey -o PasswordAuthentication=no -o KbdInteractiveAuthentication=no -o StrictHostKeyChecking=yes -o ConnectTimeout=12 '.split()
def save(name,obj):(out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
def transmit(data):
    proc.stdin.write(data+'\n');proc.stdin.flush()
def waitfor(target):
    for line in proc.stdout:
        if line.startswith('ARCHIVE '):
            _,name,b=line.split()
            assert re.fullmatch(r'(write|audit)(\.response)?\.json',name)
            (out/name).write_bytes(base64.b64decode(b))
        elif line.startswith('CALL '):
            name=line.split()[1]
            assert read(out/(name+'.json'))==read(source/(name+'.json'))
            transmit(json.dumps(read(source/(name+'.response.json'))))
        else:
            print(line.strip(),flush=True)
            if line.strip()==target:return
    raise RuntimeError(target)
def browse():
    user=read(Path.home()/'.local/share/rpb-member-1212/new-member.json')
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',args=['--no-proxy-server','--disable-background-networking'])
        page=browser.new_page(viewport={'width':1440,'height':990})
        page.set_default_timeout(10000)
        page.on('response',lambda res:print('API',res.status,res.url.split('?')[0]) if res.status>=400 else None)
        page.goto(origin+'/workspace')
        page.locator('input[autocomplete=username]').fill(user['username'])
        page.locator('input[type=password]').fill(user['password'])
        page.locator('button[type=submit]').click()
        expect(page.get_by_text('退出登录',exact=True)).to_be_visible()
        area=page.get_by_role('region',name='主题综述',exact=True)
        def btn(text):return area.get_by_role('button',name=text,exact=True)
        def openc():
            page.goto(origin+'/workspace?project='+s['project'],wait_until='networkidle')
            sel=area.get_by_label('综述模型',exact=True)
            sel.select_option(sel.locator('option').filter(has_text='qwen3.8-27b').get_attribute('value'))
            pick=btn('光学干涉测量在天文学和天体测量中的应用 · V29 综述验收 1222')
            if pick.is_enabled():pick.click()
            btn('打开章节 '+orig['chapters'][0]['title']).click()
        openc()
        with page.expect_response(lambda x:x.url.endswith('/generate') and x.request.method=='POST') as response:
            start=time.monotonic()
            btn('生成章节草稿').click()
        res=response.value
        if res.status!=202:raise RuntimeError(res.status,res.json().get('error',{}).get('code'))
        job=res.json()['data']
        assert job['knowledge_version_id']==s['v2']
        save('job.json',job)
        transmit(job['task_id'])
        waitfor('FINISHED')
        def get(url):return page.request.get(origin+url).json()['data']
        result=get(job['status_url'])
        save('status.json',result)
        if result['execution_status']=='failed':
            expect(btn('生成章节草稿')).to_be_enabled(timeout=20000)
            expect(area.get_by_role('textbox',name='章节正文')).to_have_count(0)
            save('time.json',dict(seconds=round(time.monotonic()-start,2),model=sys.argv[2],failed=True))
            page.screenshot(path=str(out/'failure.png'))
            print('No draft:',result.get('error'))
            browser.close()
            return
        assert result['execution_status']=='succeeded',result.get('error')
        path='/api/v1/projects/'+s['project']+'/review-runs/'+s['review']+'/chapters/'+orig['chapters'][0]['id']
        chapter=get(path)
        chapter.pop('confirmations',None)
        save('chapter.json',chapter)
        text=chapter['content']['content']
        editor=area.get_by_role('textbox',name='章节正文')
        expect(editor).to_have_value(text,timeout=20000)
        elapsed=round(time.monotonic()-start,2)
        save('time.json',dict(seconds=elapsed,model=sys.argv[2]))
        openc()
        expect(editor).to_have_value(text)
        refreshed=get(path);refreshed.pop('confirmations',None)
        assert refreshed==chapter
        before=read(source/'chapter.json')
        assert before['content']['content']==text and before['evidence']==chapter['evidence']
        pairs=lambda c:[(i['description'],i['suggestion']) for i in c['review_history'][-1]['issues']]
        assert pairs(before)==pairs(chapter)
        sources=json.loads(read(source/'write.json')['messages'][1]['content'])['evidence']
        alltexts={v for item in sources for v in item['passages'].values()}
        excerpts=[]
        for ref in chapter['evidence']:
            x=get('/api/v1/projects/'+s['project']+'/evidence/'+ref['id']+'?knowledge_version_id='+s['v2'])
            assert x['excerpt'] in alltexts
            excerpts.append(x['excerpt'])
        print('resolved all',len(excerpts))
        save('excerpts.json',excerpts)
        rec=chapter['review_history'][-1]
        if rec.get('incomplete'):expect(area.get_by_text('章节草稿已保存，自审未完成',exact=False)).to_be_visible()
        for issue in rec['issues']:assert issue['description'] in area.text_content()
        editor.scroll_into_view_if_needed()
        page.screenshot(path=str(out/'result.png'))
        print('RELOADED',elapsed,len(text),len(chapter['evidence']),len(rec['issues']),rec.get('incomplete',False))
        browser.close()
with sp.Popen(ssh+['-o','ExitOnForwardFailure=yes','-L',f'127.0.0.1:{port}:'+sock,'hyz@192.168.252.143',cmd],stdin=sp.PIPE,stdout=sp.PIPE,text=True) as proc:
    try:
        transmit(base64.b64encode(code.encode()).decode())
        waitfor('READY')
        browse()
    finally:
        if proc.poll() is None:
            transmit('stop')
            for line in proc.stdout:print(line[:170].strip())
            assert proc.wait()==0
