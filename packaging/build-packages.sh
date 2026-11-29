#!/usr/bin/env bash
# Build ForgeSync .deb and .rpm packages with a vendored Python library tree.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
VERSION="$(python3 -c "import forgesync; print(forgesync.__version__)")"
PAYLOAD="$ROOT/packaging/payload"
DIST="$ROOT/dist-packages"
NFPM_VERSION="${NFPM_VERSION:-2.41.3}"
ARCH="$(uname -m)"
case "$ARCH" in
  x86_64) NFPM_ARCH="amd64" ;;
  aarch64) NFPM_ARCH="arm64" ;;
  *) echo "Unsupported architecture: $ARCH" >&2; exit 1 ;;
esac

rm -rf "$PAYLOAD"
mkdir -p "$PAYLOAD/opt/forgesync/lib" "$PAYLOAD/usr/bin" "$PAYLOAD/usr/share/applications" \
  "$PAYLOAD/usr/share/icons/hicolor/scalable/apps" "$DIST"

python3 -m pip install --disable-pip-version-check --target "$PAYLOAD/opt/forgesync/lib" "$ROOT"
find "$PAYLOAD" -type d -name __pycache__ -prune -exec rm -rf {} +
find "$PAYLOAD" -type d -name tests -prune -exec rm -rf {} +

cat > "$PAYLOAD/usr/bin/forgesync" <<'EOF'
#!/bin/sh
cd /
export PYTHONNOUSERSITE=1
export PYTHONPATH="/opt/forgesync/lib${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m forgesync "$@"
EOF
chmod 755 "$PAYLOAD/usr/bin/forgesync"

sed 's|^Exec=.*|Exec=/usr/bin/forgesync|' "$ROOT/share/applications/forgesync.desktop" \
  > "$PAYLOAD/usr/share/applications/forgesync.desktop"
install -m 644 "$ROOT/share/icons/hicolor/scalable/apps/forgesync.svg" \
  "$PAYLOAD/usr/share/icons/hicolor/scalable/apps/forgesync.svg"

NFPM_BIN="$ROOT/packaging/nfpm"
if [[ ! -x "$NFPM_BIN" ]]; then
  tmp="$(mktemp -d)"
  curl -fsSL "https://github.com/goreleaser/nfpm/releases/download/v${NFPM_VERSION}/nfpm_${NFPM_VERSION}_Linux_${ARCH}.tar.gz" \
    | tar -xz -C "$tmp" nfpm
  mv "$tmp/nfpm" "$NFPM_BIN"
  chmod 755 "$NFPM_BIN"
  rm -rf "$tmp"
fi

cat > "$ROOT/packaging/nfpm.yaml" <<EOF
name: forgesync
arch: ${NFPM_ARCH}
platform: linux
version: ${VERSION}
section: net
priority: optional
maintainer: "Open Stack Forge <cgould@openstackforge.ca>"
description: |
  Two-way folder sync for Google Drive, OneDrive, and SharePoint.
  ForgeSync watches the local folder and polls the cloud.
  rclone 1.66 or newer is required for two-way sync.
  If the packaged rclone is older, ForgeSync explains how to upgrade it.
vendor: Open Stack Forge
homepage: https://github.com/open-stack-forge/forgesync
license: MIT
depends:
  - python3
  - rclone
contents:
  - src: packaging/payload/opt/forgesync
    dst: /opt/forgesync
  - src: packaging/payload/usr/bin/forgesync
    dst: /usr/bin/forgesync
    file_info:
      mode: 0755
  - src: packaging/payload/usr/share/applications/forgesync.desktop
    dst: /usr/share/applications/forgesync.desktop
  - src: packaging/payload/usr/share/icons/hicolor/scalable/apps/forgesync.svg
    dst: /usr/share/icons/hicolor/scalable/apps/forgesync.svg
overrides:
  deb:
    depends:
      - python3 (>= 3.10)
      - rclone
      - libegl1
      - libgl1
      - libglib2.0-0
      - libdbus-1-3
      - libfontconfig1
      - libxkbcommon0
      - libxcb1
      - libxcb-cursor0
      - libxcb-icccm4
      - libxcb-image0
      - libxcb-keysyms1
      - libxcb-randr0
      - libxcb-render-util0
      - libxcb-shape0
      - libxi6
      - libsm6
      - libice6
  rpm:
    depends:
      - python3 >= 3.10
      - rclone
      - mesa-libEGL
      - mesa-libGL
      - glib2
      - dbus-libs
      - fontconfig
      - libxkbcommon
      - libxcb
      - xcb-util-cursor
      - xcb-util-wm
      - xcb-util-image
      - xcb-util-keysyms
      - libX11
      - libXi
      - libSM
      - libICE
EOF

"$NFPM_BIN" package --config "$ROOT/packaging/nfpm.yaml" --packager deb --target "$DIST/"
"$NFPM_BIN" package --config "$ROOT/packaging/nfpm.yaml" --packager rpm --target "$DIST/"
echo "Packages:"
ls -lh "$DIST"
