#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(./cli/vibegateway-cli --version)
name="VibeGateway-CLI-$version-linux-$(uname -m)"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir -p release
root="$work/$name"
install -Dm755 cli/vibegateway-cli "$root/cli/vibegateway-cli"
install -Dm644 native/src/library.py "$root/native/src/library.py"
install -Dm755 native/target/release/vibegateway-orca "$root/native/target/release/vibegateway-orca"
install -m644 LICENSE cli/README.md "$root/"
ln -s cli/vibegateway-cli "$root/vibegateway-cli"
tar -czf "release/$name.tar.gz" -C "$work" "$name"
echo "release/$name.tar.gz"
