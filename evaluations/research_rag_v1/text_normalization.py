"""Authorized evaluation normalization. Originals remain immutable sidecar files."""
import hashlib,json,os
from pathlib import Path

def normalize(text):
    offsets=[i for i,c in enumerate(text) if c=='\x00']
    normalized=text.replace('\x00','\ufffd')
    return normalized,dict(rule='nul-to-ufffd-v1',original_sha256=hashlib.sha256(text.encode()).hexdigest(),normalized_sha256=hashlib.sha256(normalized.encode()).hexdigest(),unicode_offsets=offsets,original_codepoint='U+0000',replacement_codepoint='U+FFFD',offset_unit='Unicode code points',length_preserved=len(text)==len(normalized))

def preserve(path,data):
    if path.exists():
        if path.read_bytes()!=data:raise ValueError('Refusing to overwrite original normalization artifact')
        return
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as f:f.write(data)

def prepare_text(result,folder,version):
    text=result.get('text')
    if not isinstance(text,str):return result
    folder.mkdir(parents=True,exist_ok=True)
    normalized,record=normalize(text)
    preserve(folder/(version+'.original.txt'),text.encode())
    preserve(folder/(version+'.normalized.txt'),normalized.encode())
    preserve(folder/(version+'.normalization.json'),(json.dumps(record,ensure_ascii=False,indent=2)+'\n').encode())
    return {**result,'text':normalized}
