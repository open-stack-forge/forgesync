import gzip
import importlib.util
from pathlib import Path


def _load_compose():
    path = Path(__file__).resolve().parents[1] / "packaging" / "compose-appstream.py"
    spec = importlib.util.spec_from_file_location("compose_appstream", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_appstream_catalog_embeds_local_screenshots(tmp_path: Path):
    module = _load_compose()
    root = Path(__file__).resolve().parents[1]
    prefix = tmp_path / "app"
    metainfo_dest = prefix / "share" / "metainfo" / f"{module.APP_ID}.metainfo.xml"
    icon_dest = prefix / "share" / "icons" / "hicolor" / "128x128" / "apps" / f"{module.APP_ID}.png"
    shots = prefix / "share" / "forgesync"
    metainfo_dest.parent.mkdir(parents=True, exist_ok=True)
    icon_dest.parent.mkdir(parents=True, exist_ok=True)
    shots.mkdir(parents=True, exist_ok=True)
    metainfo_dest.write_bytes((root / "packaging" / f"{module.APP_ID}.metainfo.xml").read_bytes())
    icon_dest.write_bytes((root / "packaging" / f"{module.APP_ID}.png").read_bytes())
    for name in ("screenshot-light.png", "screenshot-dark.png"):
        (shots / name).write_bytes((root / "docs" / name).read_bytes())

    catalog = module.compose(prefix)
    xml = gzip.decompress(catalog.read_bytes()).decode("utf-8")
    assert "screenshot-light.png" in xml
    assert "screenshot-dark.png" in xml
    assert "info@openstackforge.ca" in xml
    assert 'media_baseurl="media:/"' in xml
    assert (prefix / "share" / "app-info" / "media" / "screenshot-light.png").is_file()
    assert (prefix / "share" / "app-info" / "icons" / "flatpak" / "128x128" / f"{module.APP_ID}.png").is_file()


def test_third_party_notices_cover_vendored_projects():
    root = Path(__file__).resolve().parents[1]
    notices = (root / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for required in (
        "rclone",
        "librclone.so",
        "Nick Craig-Wood",
        "PySide6-Essentials",
        "PySide6-Addons",
        "shiboken6",
        "watchdog",
        "LGPL-3.0",
        "Apache-2.0",
        "/opt/forgesync/share/doc",
        "/usr/share/doc/forgesync",
        "/app/share/doc/forgesync",
    ):
        assert required in notices
    licenses = root / "THIRD_PARTY_LICENSES"
    for name in ("rclone-MIT.txt", "Apache-2.0.txt", "LGPL-3.0.txt", "GPL-3.0.txt"):
        assert (licenses / name).is_file()
    checker = root / "packaging" / "check-notices.py"
    spec = importlib.util.spec_from_file_location("check_notices", checker)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    assert module.main(["--notices", str(root / "THIRD_PARTY_NOTICES.md")]) == 0


def test_tracked_sources_use_info_maintainer_email():
    root = Path(__file__).resolve().parents[1]
    hits = []
    for path in root.rglob("*"):
        if not path.is_file() or any(
            part in {".git", ".venv", "__pycache__", "payload", "dist-packages"}
            or part.endswith(".egg-info")
            for part in path.parts
        ):
            continue
        if path.name in {"nfpm", "nfpm.yaml"}:
            continue
        if path.suffix.lower() in {".png", ".pyc", ".svg", ".so", ".deb", ".rpm", ".gz"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        banned = "cgould@" + "openstackforge.ca"
        if banned in text:
            hits.append(str(path.relative_to(root)))
    assert hits == []
    assert "info@openstackforge.ca" in (root / "pyproject.toml").read_text(encoding="utf-8")
    assert "info@openstackforge.ca" in (root / "packaging" / "build-packages.sh").read_text(encoding="utf-8")
    assert "<update_contact>info@openstackforge.ca</update_contact>" in (
        root / "packaging" / "ca.openstackforge.ForgeSync.metainfo.xml"
    ).read_text(encoding="utf-8")


def test_flatpak_finish_args_allow_authorize():
    manifest = (Path(__file__).resolve().parents[1] / "packaging" / "ca.openstackforge.ForgeSync.yml").read_text(
        encoding="utf-8"
    )
    for required in (
        "--share=network",
        "--talk-name=org.freedesktop.portal.Desktop",
        "--talk-name=org.freedesktop.portal.OpenURI",
        "--env=BROWSER=xdg-open",
        "/app/lib/librclone.so",
        "FORGESYNC_LIBRCLONE",
    ):
        assert required in manifest
    wrapper = (Path(__file__).resolve().parents[1] / "packaging" / "forgesync-wrapper.sh").read_text(encoding="utf-8")
    assert "BROWSER=" in wrapper
    assert "xdg-open" in wrapper
    assert "FORGESYNC_LIBRCLONE" in wrapper
    from forgesync.desktop_open import fallback_open_commands, open_argv
    from forgesync.rclone_cmd import BUNDLED_CANDIDATES
    from forgesync.rclone_lib import BUNDLED_LIBS

    target = "https://accounts.google.com/o/oauth2/auth"
    argv = open_argv(target, flatpak=True)
    assert argv is not None and argv[0] in {"gio", "xdg-open"}
    assert fallback_open_commands(target)[0][0] in {"gio", "xdg-open"}
    assert "/app/bin/rclone" in BUNDLED_CANDIDATES
    assert "/app/lib/librclone.so" in BUNDLED_LIBS


def test_nfpm_tarball_uses_goreleaser_arm64_name():
    script = (Path(__file__).resolve().parents[1] / "packaging" / "build-packages.sh").read_text(encoding="utf-8")
    assert 'NFPM_TARBALL_ARCH="arm64"' in script
    assert "Linux_${NFPM_TARBALL_ARCH}.tar.gz" in script
    assert "Linux_${ARCH}.tar.gz" not in script
