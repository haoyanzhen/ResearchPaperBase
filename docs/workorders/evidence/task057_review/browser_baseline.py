"""Exercise the existing joint Project workspace without creating a Review Run."""
import json
import re
import sys
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

out = Path(__file__).resolve().parent
joint = out.parent / 'task056_real_eval/joint-20261126'
sys.path.insert(0, str(joint))
from run import local, rt

release = json.loads((joint / 'readback.json').read_text())
assert (rt.DB / 'target.json').is_file() and rt.STATE.is_file()
with rt.r.environment(local_configuration=True) as (_, _, app, _, _):
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=8765, lifespan='off', access_log=False))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started or not thread.is_alive():
                break
            time.sleep(.05)
        assert server.started
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={'width': 1440, 'height': 980})
            page.goto('http://127.0.0.1:8765/workspace')
            account = json.loads((local / 'account.local.json').read_text())
            page.get_by_label('用户名或邮箱').fill(account['username'])
            page.get_by_label('密码', exact=True).fill(account['password'])
            page.get_by_role('button', name='登录账号').click()
            page.locator(f'a[href="/workspace?project={release["project"]}"]').first.click()
            expect(page.get_by_label('研究会话标题')).to_be_visible()
            project = 'http://127.0.0.1:8765/api/v1/projects/' + release['project']
            got = page.request.get(project).json()['data']
            assert got['default_knowledge_version_id'] == release['version']
            model = page.locator('option').filter(has_text=re.compile('qwen3.8-27b', re.I)).first
            model.wait_for(state='attached')
            actions = page.get_by_role('button').all_text_contents() + page.get_by_role('link').all_text_contents()
            review = page.request.get(project + '/review-runs')
            print(json.dumps(dict(project=release['project'], version=release['version'], model=model.text_content(),
                                  browser=browser.version, review_actions=[label for label in actions if re.search('综述|大纲|review',label,re.I)],
                                  review_status=review.status, review_type=review.headers.get('content-type')), ensure_ascii=False))
            page.screenshot(path=out/'workspace.png', full_page=True)
            browser.close()
    finally:
        server.should_exit = True
        thread.join(10)
