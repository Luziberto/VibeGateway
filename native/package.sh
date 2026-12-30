#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(sed -n 's/^version = "\(.*\)"$/\1/p' native/Cargo.toml)
if [[ "$(uname -m)" != x86_64 ]]; then echo "Pacote configurado para Linux x86_64" >&2; exit 1; fi
name="VibeGateway-Native-$version-linux-x86_64"
mkdir -p release
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
out="$PWD/release"
root="$work/$name"
mkdir -p "$root/usr/bin" "$root/usr/share/applications" "$root/usr/share/icons/hicolor/512x512/apps"
install -m755 native/target/release/{vibegateway,vibegateway-ui,vibegateway-bridge,vibegateway-orca} "$root/usr/bin/"
install -Dm644 third_party/freellmapi/LICENSE "$root/usr/share/doc/vibegateway-native/freellmapi-LICENSE"
install -m644 desktop/icon.png "$root/usr/share/icons/hicolor/512x512/apps/vibegateway-native.png"
cat > "$root/usr/share/applications/vibegateway-native.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=VibeGateway Native
Exec=vibegateway
Icon=vibegateway-native
Categories=Development;
Terminal=false
DESKTOP
cat > "$root/AppRun" <<'RUN'
#!/bin/sh
dir="$(dirname "$(readlink -f "$0")")"
if [ "$dir" = "${APPDIR:-}" ] && [ -n "${APPIMAGE:-}" ]; then export VG_NATIVE_APPIMAGE="$APPIMAGE"; fi
exec "$dir/usr/bin/vibegateway" "$@"
RUN
chmod +x "$root/AppRun"
cp "$root/usr/share/applications/vibegateway-native.desktop" "$root/"
cp desktop/icon.png "$root/vibegateway-native.png"
tar -czf "$out/$name.tar.gz" -C "$work" "$name"
runtime="${APPIMAGE_RUNTIME:-$HOME/.cache/electron-builder/appimage/appimage-12.0.1/runtime-x64}"
if [[ -f "$runtime" ]] && command -v mksquashfs >/dev/null; then
  mksquashfs "$root" "$work/payload" -noappend -no-progress -quiet -all-root -comp xz
  cat "$runtime" "$work/payload" > "$work/image"
  install -m755 "$work/image" "$out/$name.AppImage"
fi
mkdir "$work/control"
cat > "$work/control/control" <<META
Package: vibegateway-native
Version: $version
Architecture: amd64
Section: devel
Priority: optional
Maintainer: VibeGateway
Depends: python3 (>= 3.14), libgtk-3-0, libwebkit2gtk-4.1-0, libc6 (>= 2.39), libgcc-s1
Recommends: libnotify-bin, libsecret-tools
Description: Painel local de sessões do Codex para Linux
META
# Use a distinct executable name in /usr/bin to coexist with Electron.
mkdir -p "$root/usr/lib/vibegateway-native"
mv "$root/usr/bin/"* "$root/usr/lib/vibegateway-native/"
ln -s ../lib/vibegateway-native/vibegateway "$root/usr/bin/vibegateway-native"
sed -i 's/^Exec=vibegateway$/Exec=vibegateway-native/' "$root/usr/share/applications/vibegateway-native.desktop"
cd "$work"
printf '2.0\n' >debian-binary
tar --owner=0 --group=0 -cJf control.tar.xz -C control .
tar --owner=0 --group=0 -cJf data.tar.xz -C "$root" ./usr
ar rc native.deb debian-binary control.tar.xz data.tar.xz
install -m644 native.deb "$out/vibegateway-native_${version}_amd64.deb"
