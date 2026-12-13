#!/bin/zsh
set -eu
bf_app_dir="$(cd -- "$(dirname -- "$0")" && pwd)"
cd -- "$bf_app_dir"
bf_python="python3"
if [ -x "$bf_app_dir/.venv-local/bin/python" ]; then
  bf_python="$bf_app_dir/.venv-local/bin/python"
elif [ -x "$bf_app_dir/content/.venv/bin/python" ]; then
  bf_python="$bf_app_dir/content/.venv/bin/python"
fi
if ! "$bf_python" -c 'import lxml' 2>/dev/null; then
  print '문서 생성 도구 설치가 필요합니다. 아래 명령을 프로젝트 폴더에서 실행해주세요.'
  print 'python3 -m venv .venv-local'
  print '.venv-local/bin/pip install -r requirements.txt'
  exit 1
fi
exec "$bf_python" scripts/local_app.py --open
