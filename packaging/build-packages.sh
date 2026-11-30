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
  x86_64)
    NFPM_ARCH="amd64"
    # GoReleaser uses uname -m for this tarball.
    NFPM_TARBALL_ARCH="x86_64"
    ;;
  aarch64)
    NFPM_ARCH="arm64"
    # GoReleaser names the Linux tarball arm64, not aarch64.
    NFPM_TARBALL_ARCH="arm64"
    ;;
  *) echo "Unsupported architecture: $ARCH" >&2; exit 1 ;;
esac

rm -rf "$PAYLOAD"
mkdir -p "$PAYLOAD/opt/forgesync/lib" "$PAYLOAD/opt/forgesync/share/doc/licenses" \
  "$PAYLOAD/usr/bin" "$PAYLOAD/usr/share/applications" \
  "$PAYLOAD/usr/share/icons/hicolor/scalable/apps" \
  "$PAYLOAD/usr/share/doc/forgesync/licenses" "$DIST"

python3 -m pip install --disable-pip-version-check --target "$PAYLOAD/opt/forgesync/lib" "$ROOT"
find "$PAYLOAD" -type d -name __pycache__ -prune -exec rm -rf {} +
find "$PAYLOAD" -type d -name tests -prune -exec rm -rf {} +

python3 "$ROOT/packaging/check-notices.py" --notices "$ROOT/THIRD_PARTY_NOTICES.md" \
  --lib "$PAYLOAD/opt/forgesync/lib"

install_doc_tree() {
  local dest="$1"
  mkdir -p "$dest/licenses"
  install -m 644 "$ROOT/LICENSE" "$dest/LICENSE"
  install -m 644 "$ROOT/THIRD_PARTY_NOTICES.md" "$dest/THIRD_PARTY_NOTICES.md"
  install -m 644 "$ROOT"/THIRD_PARTY_LICENSES/* "$dest/licenses/"
}
install_doc_tree "$PAYLOAD/opt/forgesync/share/doc"
install_doc_tree "$PAYLOAD/usr/share/doc/forgesync"

# librclone (c-shared) is the primary rclone runtime. The static binary stays
# as a fallback when the .so cannot be loaded.
bash "$ROOT/packaging/build-librclone.sh" "$PAYLOAD/opt/forgesync/lib/librclone.so"

# Official static rclone, so Ubuntu's older package is not used for sync.
RCLONE_VERSION=1.76.0
case "$ARCH" in
  x86_64)
    RCLONE_ZIP="rclone-v${RCLONE_VERSION}-linux-amd64.zip"
    RCLONE_SHA="b00f00b3266c3764413afe599d3ec316f6f43b3e0ea8a0bc1d186d2133e46df7"
    RCLONE_MEMBER="rclone-v${RCLONE_VERSION}-linux-amd64/rclone"
    ;;
  aarch64)
    RCLONE_ZIP="rclone-v${RCLONE_VERSION}-linux-arm64.zip"
    RCLONE_SHA="ee169016675e23a69d77240565133ff7dbc9b33d16fa8f7053d4af39f1eaeb78"
    RCLONE_MEMBER="rclone-v${RCLONE_VERSION}-linux-arm64/rclone"
    ;;
esac
RCLONE_TMP="$(mktemp -d)"
curl -fsSL "https://downloads.rclone.org/v${RCLONE_VERSION}/${RCLONE_ZIP}" -o "$RCLONE_TMP/rclone.zip"
echo "${RCLONE_SHA}  $RCLONE_TMP/rclone.zip" | sha256sum -c -
mkdir -p "$PAYLOAD/opt/forgesync/bin"
unzip -p "$RCLONE_TMP/rclone.zip" "$RCLONE_MEMBER" > "$PAYLOAD/opt/forgesync/bin/rclone"
chmod 755 "$PAYLOAD/opt/forgesync/bin/rclone"
rm -rf "$RCLONE_TMP"

cat > "$PAYLOAD/usr/bin/forgesync" <<'EOF'
#!/bin/sh
cd /
export PYTHONNOUSERSITE=1
export PATH="/opt/forgesync/bin:${PATH}"
export PYTHONPATH="/opt/forgesync/lib${PYTHONPATH:+:$PYTHONPATH}"
export FORGESYNC_LIBRCLONE="${FORGESYNC_LIBRCLONE:-/opt/forgesync/lib/librclone.so}"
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
  curl -fsSL "https://github.com/goreleaser/nfpm/releases/download/v${NFPM_VERSION}/nfpm_${NFPM_VERSION}_Linux_${NFPM_TARBALL_ARCH}.tar.gz" \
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
maintainer: "Open Stack Forge <info@openstackforge.ca>"
description: |
  Two-way folder sync for Google Drive, OneDrive, and SharePoint.
  ForgeSync watches the local folder and polls the cloud.
  This package includes rclone ${RCLONE_VERSION} as librclone.so, with the static binary as a fallback.
vendor: Open Stack Forge
homepage: https://github.com/open-stack-forge/forgesync
license: MIT
depends:
  - python3
recommends:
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
  - src: packaging/payload/usr/share/doc/forgesync
    dst: /usr/share/doc/forgesync
overrides:
  deb:
    depends:
      - python3 (>= 3.10)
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
python3 "$ROOT/packaging/check-notices.py" --notices "$ROOT/THIRD_PARTY_NOTICES.md" \
  --package-dir "$DIST"
echo "Packages:"
ls -lh "$DIST"
