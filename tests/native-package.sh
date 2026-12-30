#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
export XDG_CONFIG_HOME="$tmp" XDG_DATA_HOME="$tmp" XDG_CACHE_HOME="$tmp"
version=$(sed -n 's/^version = "\(.*\)"/\1/p' native/Cargo.toml)
app="$PWD/release/VibeGateway-Native-$version-linux-x86_64.AppImage"
(cd "$tmp" && "$app" --appimage-extract >/dev/null)
app="$tmp/squashfs-root/AppRun"
"$app" &
pid=$!
trap '"$app" --quit || true; wait "$pid" || true; rm -rf -- "$tmp"' EXIT
sleep 4
ps -p "$pid" -o pid,comm
pgrep -P "$pid" -x vibegateway-ui
"$app" --close
sleep 3
if pgrep -P "$pid" -x vibegateway-ui; then exit 1; fi
awk '/^Pss:/{print "PSS (KiB), serviço sem o montador:",$2}' "/proc/$pid/smaps_rollup"
"$app"
sleep 3
pgrep -P "$pid" -x vibegateway-ui
