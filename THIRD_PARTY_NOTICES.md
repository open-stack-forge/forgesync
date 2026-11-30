# Third-party notices

ForgeSync itself is MIT licensed. See [LICENSE](LICENSE).

The `.deb`, `.rpm`, and Flatpak builds ship other software next to ForgeSync. This file lists those components, their copyright holders, and their licences. Full licence texts live in [THIRD_PARTY_LICENSES](THIRD_PARTY_LICENSES/).

Contact: Open Stack Forge \<info@openstackforge.ca\>

## Components in the release binaries

| Component | Where it is shipped | Licence | Copyright |
| --- | --- | --- | --- |
| rclone 1.76.0 (librclone) | `/opt/forgesync/lib/librclone.so` in `.deb`/`.rpm`; `/app/lib/librclone.so` in the Flatpak | MIT | Copyright (C) 2012 by Nick Craig-Wood http://www.craig-wood.com/nick/ |
| rclone 1.76.0 (static binary fallback) | `/opt/forgesync/bin/rclone` in `.deb`/`.rpm`; `/app/bin/rclone` in the Flatpak | MIT | Copyright (C) 2012 by Nick Craig-Wood http://www.craig-wood.com/nick/ |
| PySide6-Essentials | `/opt/forgesync/lib` in `.deb`/`.rpm`; `io.qt.PySide.BaseApp` in the Flatpak | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | Copyright (C) The Qt Company Ltd. and other contributors. Qt for Python Team \<pyside@qt-project.org\> |
| PySide6-Addons | same as PySide6-Essentials | same | same |
| shiboken6 | `/opt/forgesync/lib` in `.deb`/`.rpm`; BaseApp in the Flatpak | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | Copyright (C) The Qt Company Ltd. and other contributors. Qt for Python Team \<pyside@qt-project.org\> |
| Qt libraries used by PySide6 | loaded from those Python packages, or from `org.kde.Platform` in the Flatpak | LGPL-3.0 | Copyright (C) The Qt Company Ltd. and other contributors |
| watchdog | `/opt/forgesync/lib` in `.deb`/`.rpm`; `/app` in the Flatpak | Apache-2.0 | Copyright the Watchdog authors, including Yesudeep Mangalapilly, Google, Inc., and Mickaël Schoentgen |

The `.deb` and `.rpm` install those Python packages with `pip` into `/opt/forgesync/lib`. The list above is the set of distributions that install produces, other than ForgeSync itself. The Flatpak installs ForgeSync and watchdog into `/app`, takes PySide6 and Qt from the KDE runtime and the PySide BaseApp, and bundles rclone 1.76.0 as `librclone.so` (with the static binary as a fallback).

CPython itself is not vendored; the packages depend on the system `python3`.

## How the LGPL libraries are linked, and how to replace them

PySide6, shiboken6, and Qt are **dynamically linked**. ForgeSync imports them at runtime through CPython. It does not statically link Qt into a ForgeSync binary.

Corresponding source:

- PyPI sdists and wheels: [PySide6-Essentials](https://pypi.org/project/PySide6-Essentials/), [PySide6-Addons](https://pypi.org/project/PySide6-Addons/), [shiboken6](https://pypi.org/project/shiboken6/)
- Qt for Python source: <https://code.qt.io/cgit/pyside/pyside-setup.git> and <https://download.qt.io/official_releases/QtForPython/>
- Qt source: <https://code.qt.io/cgit/qt/> and <https://download.qt.io/official_releases/qt/>
- watchdog source: <https://github.com/gorakhargosh/watchdog>
- rclone source: <https://github.com/rclone/rclone>

To replace the Python libraries in a `.deb` or `.rpm` install, stop ForgeSync and replace the matching directories under `/opt/forgesync/lib` (at least `PySide6/` and `shiboken6/`) with another build of the same Python ABI. `/usr/bin/forgesync` puts `/opt/forgesync/lib` first on `PYTHONPATH`, so the replacement is used on the next launch. You can also run ForgeSync from a source checkout against distribution packages of PySide6 instead of the bundled tree.

To replace rclone in those packages, replace `/opt/forgesync/lib/librclone.so` (and optionally `/opt/forgesync/bin/rclone`) with another rclone 1.66 or newer build.

In the Flatpak, Qt comes from `org.kde.Platform` and PySide6 from `io.qt.PySide.BaseApp`. Source for those runtimes is published through Flathub and KDE (`org.kde.Sdk`, corresponding source refs, and <https://invent.kde.org>). Bundled librclone is `/app/lib/librclone.so`; the fallback binary is `/app/bin/rclone`. Watchdog is the Python package under `/app`. Replacing them means rebuilding the Flatpak or using a locally modified runtime.

## rclone licence (MIT)

Copyright (C) 2012 by Nick Craig-Wood http://www.craig-wood.com/nick/

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.

The same text is in [THIRD_PARTY_LICENSES/rclone-MIT.txt](THIRD_PARTY_LICENSES/rclone-MIT.txt).

## Other full licence texts

- Apache License 2.0 (watchdog): [THIRD_PARTY_LICENSES/Apache-2.0.txt](THIRD_PARTY_LICENSES/Apache-2.0.txt)
- GNU Lesser General Public License version 3 (PySide6, shiboken6, Qt): [THIRD_PARTY_LICENSES/LGPL-3.0.txt](THIRD_PARTY_LICENSES/LGPL-3.0.txt)
- GNU General Public License version 3 (referenced by LGPL-3.0, and an option on the PySide6 wheels): [THIRD_PARTY_LICENSES/GPL-3.0.txt](THIRD_PARTY_LICENSES/GPL-3.0.txt)

Installed copies of this file and those licence texts are in `/usr/share/doc/forgesync` and `/opt/forgesync/share/doc` for the `.deb`/`.rpm`, and in `/app/share/doc/forgesync` for the Flatpak.
