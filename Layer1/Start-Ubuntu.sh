#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
if [ -f .runtime/env.sh ]; then
    rt=$PWD/.runtime
    . "$rt/env.sh"
fi
command -v python3 >/dev/null || { echo '需要系統 Python 3.9 以上。' >&2; exit 1; }
command -v git >/dev/null || { echo '需要 Git，請使用本地套件庫準備。' >&2; exit 1; }
python3 -EsB -X utf8 check_ubuntu.py "${1:-}"
case "${1:-}" in
  --check) exit 0 ;;
  --self-test) exec python3 -EsB -X utf8 -m unittest -v test_parser_port test_source_audit test_gap_review test_pp test_issue1557 test_issue_bench test_retrieval test_pilot test_semantic test_legacy_sql test_form_sql test_sql_paths test_sql_random test_sql61 ;;
  --neural-check) sha256sum --quiet -c validation/models.sha256
    exec python3 -EsSB -X utf8 offline_worker.py --check ;;
  --semantic-test) shift; exec python3 -EsB -X utf8 sem_eval.py "$@" ;;
  --neural-test) shift; exec python3 -EsSB -X utf8 validate_neural.py "$@" ;;
  --retrieve-test) shift; exec python3 -EsB -X utf8 issue_search.py "$@" ;;
  --issue-bench) shift; exec python3 -EsB -X utf8 issue_bench.py "$@" ;;
  --issue-1557) exec python3 -EsB -X utf8 -m unittest -v test_issue1557 ;;
  --practice) shift; exec python3 -EsB -X utf8 pattern_demo.py "$@" ;;
  *) exec python3 -EsB -X utf8 app.py "$@" ;;
esac
