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
    assert 'media_baseurl="media:/"' in xml
    assert (prefix / "share" / "app-info" / "media" / "screenshot-light.png").is_file()
    assert (prefix / "share" / "app-info" / "icons" / "flatpak" / "128x128" / f"{module.APP_ID}.png").is_file()


def test_nfpm_tarball_uses_goreleaser_arm64_name():
    script = (Path(__file__).resolve().parents[1] / "packaging" / "build-packages.sh").read_text(encoding="utf-8")
    assert 'NFPM_TARBALL_ARCH="arm64"' in script
    assert "Linux_${NFPM_TARBALL_ARCH}.tar.gz" in script
    assert "Linux_${ARCH}.tar.gz" not in script
