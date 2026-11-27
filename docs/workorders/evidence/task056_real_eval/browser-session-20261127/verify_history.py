"""Check the actual outbound 27B messages against the Chromium-visible session."""
import json
import sys
from pathlib import Path

folder = Path(__file__).resolve().parent / sys.argv[1]
observed = json.loads((folder / 'observations.json').read_text())
turns = observed['turns']
assert len(turns) == 3 and observed['reopen_verified'] and not observed['page_errors']
requests = []
for line in (folder / 'model-calls.jsonl').open():
    event = json.loads(line)
    if event['path'] != '/chat/completions':
        continue
    request = event['request']
    messages = request['messages']
    if messages[0]['content'].startswith('Answer the current research question'):
        assert request['model'] == 'qwen3.8-27b'
        requests.append(messages)
assert len(requests) == len(turns)
history = []
for messages, turn in zip(requests, turns, strict=True):
    assert messages[1:-1] == history
    payload = json.loads(messages[-1]['content'])
    assert payload['question'] == turn['question']
    assert all(item['evidence']['knowledge_version_id'] == observed['version'] for item in payload['evidence'])
    assert all(ref['page'] == 2 for ref in turn['references'])
    print(f"prior messages {len(history)}, citations {len(turn['references'])}, model history and current question verified")
    history.extend([dict(role='user',content=turn['question']),dict(role='assistant',content=turn['answer'])])
