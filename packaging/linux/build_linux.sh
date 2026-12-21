# CogniFinance Linux build/package recipe (Python 3.14 + PyInstaller one-dir).
#
# THIS SCRIPT HAS NOT BEEN RUN ON THIS MACHINE: the build host is Windows, and
# the Linux artifacts cannot be produced here. It is the reviewed recipe for a
# Linux runner (CI uses it; see .github/workflows/package.yml).
#
# What it does:
#   1. builds the same one-directory payload the Windows build uses, via
#      packaging/cognifinance.spec;
#   2. optionally wraps it in an AppImage (packaging/linux/appimage.sh);
#   3. optionally builds a .deb (packaging/linux/build_deb.sh);
#   4. writes dist/CogniFinance-<version>-linux-x86_64.tar.gz plus SHA256SUMS.
#
# Prerequisites (Debian/Ubuntu):
#   sudo apt-get install -y build-essential python3-dev libgl1 libegl1 libxkbcommon0 \
#        libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 \
#        libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libdbus-1-3 libfontconfig1 \
#        libpulse0 file desktop-file-utils dpkg fakeroot zsync curl
#   python -m pip install -r requirements.txt pyinstaller==6.22.3
#   # the Rust core is not on PyPI; build it from source into the same venv:
#   python -m pip install maturin
#   maturin build --release --manifest-path rust_crypto/Cargo.toml --out dist/wheels
#   python -m pip install dist/wheels/cogni_vault-*.whl
#
# Usage:
#   bash packaging/linux/build_linux.sh              # tarball only
#   bash packaging/linux/build_linux.sh --appimage   # tarball + AppImage
#   bash packaging/linux/build_linux.sh --deb        # tarball + .deb
#   bash packaging/linux/build_linux.sh --all
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${HERE}/../.." && pwd)"
DIST_DIR="${REPO_ROOT}/dist"
BUILD_DIR="${REPO_ROOT}/build"
PYTHON="${PYTHON:-python3}"
VERSION="$("${PYTHON}" - <<'PY'
import re, pathlib
text = pathlib.Path("config.py").read_text(encoding="utf-8")
match = re.search(r'^APP_VERSION\s*=\s*["\']([0-9]+\.[0-9]+\.[0-9]+)["\']', text, re.M)
if not match:
    raise SystemExit("APP_VERSION not found in config.py")
print(match.group(1))
PY
)"

DO_APPIMAGE=0
DO_DEB=0
for arg in "$@"; do
  case "${arg}" in
    --appimage) DO_APPIMAGE=1 ;;
    --deb) DO_DEB=1 ;;
    --all) DO_APPIMAGE=1; DO_DEB=1 ;;
    *) echo "unknown argument: ${arg}" >&2; exit 2 ;;
  esac
done

cd "${REPO_ROOT}"
echo "==> CogniFinance ${VERSION} Linux build (PyInstaller one-dir)"
"${PYTHON}" -m PyInstaller --noconfirm --clean \
  --distpath "${DIST_DIR}" --workpath "${BUILD_DIR}" \
  packaging/cognifinance.spec

BUNDLE="${DIST_DIR}/CogniFinance"
test -x "${BUNDLE}/CogniFinance" || { echo "missing ${BUNDLE}/CogniFinance" >&2; exit 1; }

# Ship the notices next to the binary (LGPLv3 obligation for Qt/PySide6).
cp -r packaging/LICENSES "${BUNDLE}/LICENSES"

TARBALL="${DIST_DIR}/CogniFinance-${VERSION}-linux-x86_64.tar.gz"
rm -f "${TARBALL}"
tar -C "${DIST_DIR}" -czf "${TARBALL}" CogniFinance
echo "==> wrote ${TARBALL}"

if [ "${DO_APPIMAGE}" -eq 1 ]; then
  bash "${HERE}/appimage.sh" "${BUNDLE}" "${VERSION}"
fi
if [ "${DO_DEB}" -eq 1 ]; then
  bash "${HERE}/build_deb.sh" "${BUNDLE}" "${VERSION}"
fi

# SHA256SUMS.txt is append-or-replace per artifact so Windows and Linux
# checksums can share the same file on a release page.
SUMS="${DIST_DIR}/SHA256SUMS.txt"
for artifact in "${TARBALL}" "${DIST_DIR}/CogniFinance-${VERSION}-x86_64.AppImage" "${DIST_DIR}/cognifinance_${VERSION}_amd64.deb"; do
  if [ -f "${artifact}" ]; then
    name="$(basename "${artifact}")"
    hash="$(sha256sum "${artifact}" | awk '{print $1}')"
    if [ -f "${SUMS}" ]; then
      grep -v " ${name}\$" "${SUMS}" > "${SUMS}.tmp" || true
      mv "${SUMS}.tmp" "${SUMS}"
    fi
    printf '%s  %s\n' "${hash}" "${name}" >> "${SUMS}"
    echo "==> sha256 ${hash}  ${name}"
  fi
done

echo "==> Linux packaging complete (dist/)"
