#!/bin/sh
# npm runs scripts at the checkout root, including from nested directories.
set -eu
unset PYTHONHOME PYTHONPATH
command -v graphify >/dev/null || { echo 'Graphify unavailable; use rg.' >&2; exit 127; }
case "${1-}" in
  callers|callees|path|query|affected|def|importers|tests|chain|outline)
    # Fresh worktrees do not inherit the ignored index. Only bootstrap on demand.
    if [ "$#" -gt 1 ] && [ ! -s graphify-out/graph.json ]; then
      mkdir -p graphify-out
      (
        flock -w 30 9
        if [ ! -s graphify-out/graph.json ]; then
          graphify update . --no-cluster >graphify-out/bootstrap.log 2>&1 ||
            { tail -n 4 graphify-out/bootstrap.log >&2; exit 1; }
        fi
      ) 9>graphify-out/bootstrap.lock
    fi
    ;;
esac
exec graphify "$@"
