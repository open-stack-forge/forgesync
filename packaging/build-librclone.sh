#!/usr/bin/env bash
# Build librclone.so (rclone c-shared) for the current architecture.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ $# -ge 1 ]]; then
  DEST="$1"
  if [[ "$DEST" != /* ]]; then
    DEST="$PWD/$DEST"
  fi
else
  DEST="$ROOT/packaging/librclone.so"
fi
RCLONE_VERSION="${RCLONE_VERSION:-1.76.0}"
GO_VERSION="${GO_VERSION:-1.26.11}"
ARCH="$(uname -m)"
case "$ARCH" in
  x86_64)
    GO_ARCH="amd64"
    GO_SHA="9849f4e04ee35303714e34fbc3ac8ab44ea3e448a95aa182f91e3b9b79c710ec"
    ;;
  aarch64)
    GO_ARCH="arm64"
    GO_SHA="6c2f29b458b5add0835f18b776f69c8881a6d88428f1484a6da55755e620757e"
    ;;
  *)
    echo "Unsupported architecture: $ARCH" >&2
    exit 1
    ;;
esac

WORKDIR="${LIBRCLONE_WORKDIR:-$(mktemp -d)}"
cleanup() {
  if [[ -z "${LIBRCLONE_KEEP_WORKDIR:-}" ]]; then
    rm -rf "$WORKDIR"
  fi
}
trap cleanup EXIT
mkdir -p "$WORKDIR"

need_go=1
if command -v go >/dev/null 2>&1; then
  have="$(go env GOVERSION 2>/dev/null || true)"
  case "$have" in
    go1.26*|go1.27*|go1.28*) need_go=0 ;;
  esac
fi
if [[ "$need_go" -eq 1 ]]; then
  tarball="$WORKDIR/go.tar.gz"
  curl -fsSL "https://go.dev/dl/go${GO_VERSION}.linux-${GO_ARCH}.tar.gz" -o "$tarball"
  echo "${GO_SHA}  ${tarball}" | sha256sum -c -
  tar -C "$WORKDIR" -xzf "$tarball"
  export PATH="$WORKDIR/go/bin:$PATH"
  export GOROOT="$WORKDIR/go"
fi
export GOTOOLCHAIN=local
export GOPROXY="${GOPROXY:-https://proxy.golang.org,direct}"
export GO111MODULE=on
export CGO_ENABLED=1

src="$WORKDIR/rclone"
if [[ ! -d "$src/.git" ]]; then
  git clone --depth 1 --branch "v${RCLONE_VERSION}" https://github.com/rclone/rclone.git "$src"
fi
install -m 644 "$ROOT/packaging/librclone/librclone.go" "$src/librclone/librclone.go"

mkdir -p "$(dirname "$DEST")"
(
  cd "$src"
  go build -trimpath -buildmode=c-shared -o "$DEST" github.com/rclone/rclone/librclone
)
chmod 755 "$DEST"
# Header is generated next to the .so when DEST is a path; move it beside the .so.
header="${DEST%.so}.h"
if [[ -f "$src/librclone.h" && "$DEST" != "$src/librclone.so" ]]; then
  mv "$src/librclone.h" "$header"
fi
echo "Built $DEST"
ls -lh "$DEST"
