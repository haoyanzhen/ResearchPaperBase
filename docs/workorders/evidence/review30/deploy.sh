set -Eeuo pipefail
umask 077
root=$PWD
stage=$root/review30b/$1
old=$(readlink -f app/repo)
test "$old" != "$stage/repo"
test -f "$old/embedding-runtime/.venv/bin/python"
test -f "$root/app/server.py"
test "$old" = "$root/review30/v30/repo"
(cd "$root/review30b";sha256sum --quiet -c tests.sha256)
(cd "$old/.."; sha256sum --quiet -c release.sha256; test "$(sha256sum release.sha256 |cut -d" " -f1)" = "81ff15738e146a4839ef55e426df6bb9be31cef7df6f8fe9d2f929d34ef3f644")
mkdir "$stage"
tar -xf review30b/release.tgz -C "$stage"
(cd "$stage"; sha256sum --quiet -c release.sha256; sha256sum release.sha256)
cmp app/server.py "$stage/server.py"
ln -s "$root/stage16/repo/embedding-runtime/.venv" "$stage/repo/embedding-runtime/.venv"
export PYTHONPATH="$stage/repo/backend/src:$stage/repo/scripts"
export RPB_EMBEDDING_PYTHON="$stage/repo/embedding-runtime/.venv/bin/python"
export RPB_EMBEDDING_MODEL_DIR="$root/models/multilingual-e5-base"
export RPB_MEMBER_QWEN=1
venv/bin/python -c 'import run_member_tasks,run_member_research;assert run_member_research.member_provider().http.streaming_chat'
venv/bin/python "$stage/repo/scripts/run_member_research.py" --root "$root" --database rpb_test_linux_member_1212 --mode check
venv/bin/python - <<'PY'
from pathlib import Path
import sqlalchemy as sa
e=sa.create_engine(Path('private/db.env').read_text().strip().split('=',1)[1],hide_parameters=True)
with e.connect() as c:
 for table in ('research_turns','construction_runs','review_generation_tasks'):
  assert not c.exec_driver_sql("select count(*) from "+table+" where status in ('queued','running')").scalar()
PY
services=(rpb-member-1212-web rpb-member-research rpb-member-tasks)
switch_code(){
 ln -s "$1" "$stage/switch"
 mv -Tf "$stage/switch" app/repo
}
rollback(){
 set +e
 systemctl --user stop "${services[@]}"
 switch_code "$old"
 systemctl --user start "${services[@]}"
}
printf '%s\n' "$old" > "$stage/previous"
trap rollback ERR
systemctl --user stop "${services[@]}"
venv/bin/python stage16/backup.py "before_review30_$1"
switch_code "$stage/repo"
systemctl --user start "${services[@]}"
sleep 6
for name in "${services[@]}"; do systemctl --user is-active "$name"; done
curl --noproxy '*' -fsS --cacert stage16/member-test-ca.pem https://192.168.252.143:18974/workspace |grep -o 'index-[[:alnum:]_-]*.js'
systemctl --user show rpb-member-research -p ExecStart |grep 'scripts/run_member_research.py'
trap - ERR
date -Iseconds
