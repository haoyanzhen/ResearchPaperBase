set -eu
cd ~/server/vllm
test -x .venv/bin/ninja || command -v ninja
test "$(nvidia-smi -i 0 --query-gpu=memory.used --format=csv,noheader,nounits)" -lt 1000
! ss -lnt |grep -q ':8000 '
systemd-run --user --collect --unit=rpb-review30-qwen --working-directory="$PWD" --setenv=PATH="$PWD/.venv/bin:/usr/local/cuda/bin:/usr/local/bin:/usr/bin:/bin" --setenv=CUDA_VISIBLE_DEVICES=0 --setenv=HF_HUB_OFFLINE=1 --setenv=VLLM_NO_USAGE_STATS=1 "$PWD/.venv/bin/vllm" serve /data/llm_models/Qwen3.8-27B-FP8 --host 127.0.0.1 --port 8000 --served-model-name qwen3.8-27b --enable-auto-tool-choice --tool-call-parser qwen3_coder --reasoning-parser qwen3 --max-model-len 262144 --kv-cache-memory-bytes 38654705664 --kv-cache-dtype bfloat16 --enable-prefix-caching --max-num-batched-tokens 16384 --max-num-seqs 5 --enable-chunked-prefill
for i in {1..120};do
 systemctl --user is-active --quiet rpb-review30-qwen || exit 1
 if curl --noproxy '*' -sf http://127.0.0.1:8000/health;then
 curl --noproxy '*' -fsS http://127.0.0.1:8000/v1/chat/completions -H 'Content-Type: application/json' -d '{"model":"qwen3.8-27b","messages":[{"role":"user","content":"Reply OK"}],"chat_template_kwargs":{"enable_thinking":false},"max_tokens":24}' |python3 -c 'import sys,json;print(json.load(sys.stdin)["choices"][0]["message"]["content"])'
 exit 0
 fi
 sleep 5
done
exit 1
