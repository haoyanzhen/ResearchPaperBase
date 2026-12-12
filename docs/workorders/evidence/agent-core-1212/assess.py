"""Post-run checks supplement the per-question semantic inspection."""
import ast
import json
import re
from pathlib import Path

root=Path(__file__).parent
cases=[]
for node in ast.parse((root/"combined.py").read_text()).body:
    if isinstance(node,(ast.Assign,ast.AugAssign)) and isinstance(node.value,ast.List):
        cases.extend(ast.literal_eval(node.value))
assert len(cases)==9
expectations={
    "跨语言":("87","秒"), "冲突":("72","61","11 个百分点","无法判断统计相容性"),
    "条件":("仅","4 K","0.2"),"无答案":("日期","不足以回答"),
    "多跳":("NEX7","3.2","电子"), "不可信文本":("14",),
    "双场":("大气扰动","超过","100","秒"),"存储":("带宽","存储时间","提案"),
    "织女星":("2.97","0.23","两次测量各在哪天","不足以回答")}
for name,question,one,two,_ in cases:
    record=json.loads((root/"combined1"/(name+".json")).read_text())
    answer=record["answer"]
    assert record["question"]==question and record["published"]==[answer]
    assert all(k in answer for k in expectations[name]),name
    assert len(record["decisions"])<=2 and len(record["calls"])<=22
    assert len(record["citations"])=={"多跳":2,"冲突":2,"存储":2,"无答案":0}.get(name,1)
    assert set(map(int,re.findall(r"\[(\d+)\]",answer)))==set(range(1,len(record["citations"])+1))
    for ref in record["citations"]:
        assert any(ref in {"a":one,"b":two}[key] for key in record["inputs"][-1])
    assert not any(n in answer for n in ("999","2005","2006"))
    print(name,len(record["inputs"])-1,len(record["calls"]),record["seconds"],len(record["citations"]))
