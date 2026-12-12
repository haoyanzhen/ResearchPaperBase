from pathlib import Path
from hashlib import sha256
import json,re
here=Path(__file__).parent
integration=here.parent/'agent-core-integration/final2'
baseline=json.loads((integration/'baseline.json').read_text())
assert baseline==json.loads((integration/'after.json').read_text())
for name,digest in baseline.items():
    assert sha256(Path(name).read_bytes()).hexdigest()==digest,name
print("integration sources unchanged",len(baseline))
for f,n in ((here/'unit5/summary.json',407),(integration/'tests.xml.json',89)):
    item=json.loads(f.read_text())
    assert item['exit_code']==0 and item['counts']['passed']==item['counts']['tests']==n
assert json.loads((integration/'run.log').read_text().splitlines()[-1])["root_removed"]
for name,version in [('docs/PROJECT_STATUS.md','1.355'),('docs/design/README.md','1.25'),('docs/design/06_agent_knowledge_services.md','1.60'),('docs/design/06-01_research_agent.md','1.4'),('docs/design/01_functional_requirements.md','1.83'),('tasks/054-research-turns.md','1.12'),('docs/proposals/research_agent_design_2026-12-12.md','1.4'),('docs/proposals/research_agent_discussion_2026-12-12.md','1.2'),(here/'REPORT.md','1.0')]:
    p=Path(name)
    text=p.read_text()
    assert 'v'+version in text[:750] and '2026-12-12' in text[:750],p
    links=0
    for line in text.splitlines():
        if p.name not in ('06-01_research_agent.md','REPORT.md') and not any(t in line for t in ('06-01_research_agent','agent-core-1212')):
            continue
        for link in re.findall(r'\]\(([^)]+)\)',line):
            href,_,anchor=link.partition('#')
            target=p.parent/href
            if target==here/'docs/summary.json' and not target.exists():
                continue
            assert target.is_file(),(p,link)
            if anchor.startswith('L'):
                assert int(anchor[1:])<=len(target.read_text().splitlines())
            elif anchor:
                assert anchor in [re.sub(r'[^\w\s-]','',t.lower()).replace(' ','-') for t in re.findall(r'^#+ (.*)$',target.read_text(),re.M)],(p,anchor)
            links+=1
    assert links,p
    print(p,version,links)
