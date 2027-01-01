#!/bin/sh
# Build release packages from a built ./bpython binary.
#
#   tools/package.sh <version> <outdir>
#
# Produces in <outdir>:
#   bpython-<ver>-linux-<arch>.tar.gz   staged usr/ tree
#   bpython_<ver>-1_<deb-arch>.deb      dpkg-deb package
#   bpython-<ver>-1.<rpm-arch>.rpm      rpmbuild package
#
# Layout: /usr/bin/bpython, /usr/lib/bpython/stdlib,
# /usr/share/doc/bpython/{LICENSE,LICENSE.python,README.md}, /usr/share/man/man1.
set -eu

VER=${1:?usage: tools/package.sh <version> <outdir>}
OUT=${2:?usage: tools/package.sh <version> <outdir>}
ROOT=$(CDPATH="" cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
test -x ./bpython || { echo "package: ./bpython not built" >&2; exit 1; }

case "$(uname -m)" in
    x86_64)  TARCH=x86_64; DEBARCH=amd64; RPMARCH=x86_64 ;;
    aarch64) TARCH=arm64;  DEBARCH=arm64; RPMARCH=aarch64 ;;
    *) echo "package: unsupported arch $(uname -m)" >&2; exit 1 ;;
esac

mkdir -p "$OUT"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

# Stage the common usr/ tree.
STAGE="$WORK/stage"
mkdir -p "$STAGE/usr/bin" "$STAGE/usr/lib/bpython" \
         "$STAGE/usr/share/doc/bpython" "$STAGE/usr/share/man/man1"
cp ./bpython "$STAGE/usr/bin/bpython"
chmod 755 "$STAGE/usr/bin/bpython"
cp -a stdlib "$STAGE/usr/lib/bpython/stdlib"
find "$STAGE/usr/lib/bpython/stdlib" -type d -name __pycache__ \
    -exec rm -rf {} + 2>/dev/null || true
cp LICENSE LICENSE.python README.md "$STAGE/usr/share/doc/bpython/"
cp man/bpython.1 "$STAGE/usr/share/man/man1/bpython.1"
chmod 644 "$STAGE/usr/share/doc/bpython/"* "$STAGE/usr/share/man/man1/bpython.1"

# Tarball.
mkdir -p "$WORK/pkg/bpython-${VER}-linux-${TARCH}"
cp -a "$STAGE/usr" "$WORK/pkg/bpython-${VER}-linux-${TARCH}/"
TARBALL="$OUT/bpython-${VER}-linux-${TARCH}.tar.gz"
tar -czf "$TARBALL" -C "$WORK/pkg" "bpython-${VER}-linux-${TARCH}"

# deb.
DEBROOT="$WORK/debroot"
cp -a "$STAGE" "$DEBROOT"
mkdir -p "$DEBROOT/DEBIAN"
cat > "$DEBROOT/DEBIAN/control" <<EOF
Package: bpython
Version: ${VER}-1
Section: interpreters
Priority: optional
Architecture: ${DEBARCH}
Maintainer: Jeff Garzik <jgarzik@bpython.dev>
Depends: libc6, zlib1g, libbz2-1.0, liblzma5, libexpat1, libffi8, libsqlite3-0, libssl3, libncursesw6, libpanelw6, libtinfo6
Description: free-threaded CPython 3.12 interpreter written in Blood
 bpython runs Python 3.12 programs with a free-threaded interpreter
 implemented in the Blood language.
EOF
DEB="$OUT/bpython_${VER}-1_${DEBARCH}.deb"
dpkg-deb --build --root-owner-group "$DEBROOT" "$DEB" >/dev/null

# rpm.
RPMTOP="$WORK/rpm"
mkdir -p "$RPMTOP/BUILD" "$RPMTOP/RPMS" "$RPMTOP/SRPMS" \
         "$RPMTOP/SOURCES" "$RPMTOP/SPECS"
cat > "$RPMTOP/SPECS/bpython.spec" <<EOF
Name:           bpython
Version:        ${VER}
Release:        1%{?dist}
Summary:        free-threaded CPython 3.12 interpreter written in Blood
License:        MIT
BuildArch:      ${RPMARCH}
Requires:       glibc, zlib, bzip2-libs, xz-libs, expat, libffi, sqlite-libs, openssl-libs, ncurses-libs

%description
bpython runs Python 3.12 programs with a free-threaded interpreter
implemented in the Blood language.

%install
mkdir -p %{buildroot}/usr/bin %{buildroot}/usr/lib/bpython \\
         %{buildroot}/usr/share/doc/bpython \\
         %{buildroot}/usr/share/man/man1
cp ${STAGE}/usr/bin/bpython %{buildroot}/usr/bin/bpython
chmod 755 %{buildroot}/usr/bin/bpython
cp -a ${STAGE}/usr/lib/bpython/stdlib %{buildroot}/usr/lib/bpython/stdlib
cp ${STAGE}/usr/share/doc/bpython/LICENSE \\
   ${STAGE}/usr/share/doc/bpython/LICENSE.python \\
   ${STAGE}/usr/share/doc/bpython/README.md \\
   %{buildroot}/usr/share/doc/bpython/
cp ${STAGE}/usr/share/man/man1/bpython.1 \\
   %{buildroot}/usr/share/man/man1/bpython.1

%files
/usr/bin/bpython
/usr/lib/bpython/stdlib/*
/usr/share/doc/bpython/*
/usr/share/man/man1/bpython.1*

%changelog
* Tue Dec 29 2026 Jeff Garzik <jgarzik@bpython.dev> - ${VER}-1
- First release.
EOF
# rpmbuild reads rpmrc from the compiled-in prefix. When rpm is
# extracted under a private root (no root access), bind it with proot.
RPMCMD=""
if [ ! -f /usr/lib/rpm/rpmrc ] && command -v proot >/dev/null; then
    _rpmroot=$(dirname "$(dirname "$(command -v rpmbuild)")")
    RPMCMD="proot -b ${_rpmroot}/lib/rpm:/usr/lib/rpm"
fi
$RPMCMD rpmbuild --define "_topdir ${RPMTOP}" -bb "$RPMTOP/SPECS/bpython.spec" >/dev/null
RPM="$OUT/bpython-${VER}-1.${RPMARCH}.rpm"
mv "$RPMTOP/RPMS/${RPMARCH}/bpython-${VER}-1.${RPMARCH}.rpm" "$RPM"

echo "package: built"
ls -l "$TARBALL" "$DEB" "$RPM"
