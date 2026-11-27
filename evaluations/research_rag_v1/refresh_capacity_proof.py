"""Refresh exact tokenizer/template evidence under the current bounded authorization."""
import json
from compatibility_probe import call, OUT, MODEL


def main():
    models, version = call('/v1/models'), call('/version')
    model = next(item for item in models['data'] if item['id'] == MODEL)
    checks = []
    for name, messages in [
        ('plain', [{'role': 'user', 'content': 'Reply only OK.'}]),
        ('history', [{'role': 'user', 'content': '记住 EVAL-B-1108。'},
                     {'role': 'assistant', 'content': '已记住。'},
                     {'role': 'user', 'content': 'Repeat the marker only.'}]),
        ('json', [{'role': 'user', 'content': 'Return JSON only: an object with status equal to ok.'}]),
    ]:
        count = call('/tokenize', dict(model=MODEL, messages=messages,
                     add_generation_prompt=True, chat_template_kwargs={'enable_thinking': False}))
        response = call('/v1/chat/completions', dict(model=MODEL, messages=messages,
                        reasoning_effort='none', temperature=0, max_tokens=512, stream=False))
        choice = response['choices'][0]
        check = dict(name=name, count=count['count'], usage=response['usage'],
                     count_matches=count['count'] == response['usage']['prompt_tokens'],
                     finish_reason=choice['finish_reason'], message=choice['message'],
                     tokenize_chat_template_kwargs={'enable_thinking': False})
        checks.append(check)
        assert type(count['count']) is int and count['count'] >= 0
        assert type(response['usage']['prompt_tokens']) is int
        assert response['usage']['prompt_tokens'] >= 0 and check['count_matches']
        assert count['max_model_len'] == model['max_model_len']
        assert choice['finish_reason'] == 'stop'
    (OUT/'compatibility.json').write_text(json.dumps(dict(model=model, version=version,
             checks=checks), ensure_ascii=False, indent=2)+'\n')
    (OUT/'none-template-proof.json').write_text(json.dumps(dict(model=model, version=version,
        count=checks[0]['count'], usage_prompt_tokens=checks[0]['usage']['prompt_tokens'],
        tokenize_chat_template_kwargs={'enable_thinking': False}), indent=2)+'\n')
    print('Current model identity and no-thinking tokenizer: 3/3 exact usage matches.')


if __name__ == '__main__':
    main()
