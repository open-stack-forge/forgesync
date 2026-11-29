#!/usr/bin/env python3
"""Write Flatpak app-info catalog XML with bundled screenshot media.

flatpak-builder's default appstream-compose step needs public HTTPS screenshot
URLs. Bundling the PNGs next to the catalog lets software centers show them
without depending on a hosted image.
"""

from __future__ import annotations

import argparse
import gzip
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

APP_ID = "ca.openstackforge.ForgeSync"
SCREENSHOTS = (
    ("screenshot-light.png", "ForgeSync in the light theme", True, 1120, 740),
    ("screenshot-dark.png", "ForgeSync in the dark theme", False, 1120, 740),
)


def compose(prefix: Path) -> Path:
    prefix = Path(prefix)
    media = prefix / "share" / "app-info" / "media"
    icons_root = prefix / "share" / "app-info" / "icons" / "flatpak"
    xml_dir = prefix / "share" / "app-info" / "xmls"
    media.mkdir(parents=True, exist_ok=True)
    xml_dir.mkdir(parents=True, exist_ok=True)
    for size in (64, 128):
        (icons_root / f"{size}x{size}").mkdir(parents=True, exist_ok=True)

    icon_src = prefix / "share" / "icons" / "hicolor" / "128x128" / "apps" / f"{APP_ID}.png"
    if not icon_src.is_file():
        raise SystemExit(f"missing icon {icon_src}")
    shutil.copy2(icon_src, icons_root / "128x128" / f"{APP_ID}.png")
    shutil.copy2(icon_src, icons_root / "64x64" / f"{APP_ID}.png")

    for filename, _caption, _default, _width, _height in SCREENSHOTS:
        source = prefix / "share" / "forgesync" / filename
        if not source.is_file():
            raise SystemExit(f"missing screenshot {source}")
        shutil.copy2(source, media / filename)

    metainfo = prefix / "share" / "metainfo" / f"{APP_ID}.metainfo.xml"
    if not metainfo.is_file():
        raise SystemExit(f"missing metainfo {metainfo}")
    source_tree = ET.parse(metainfo)
    source_root = source_tree.getroot()

    catalog = ET.Element("components", version="0.16", origin="flatpak", media_baseurl="media:/")
    component = ET.SubElement(catalog, "component", type="desktop-application")
    for tag in ("id", "name", "summary", "project_license", "metadata_license"):
        node = source_root.find(tag)
        if node is not None:
            copied = ET.SubElement(component, tag)
            copied.text = (node.text or "").strip()
    developer = source_root.find("developer")
    if developer is not None:
        copied = ET.SubElement(component, "developer")
        if developer.get("id"):
            copied.set("id", developer.get("id", ""))
        name = developer.find("name")
        if name is not None:
            child = ET.SubElement(copied, "name")
            child.text = (name.text or "").strip()
    for tag in ("update_contact", "description", "launchable", "releases", "content_rating"):
        node = source_root.find(tag)
        if node is not None:
            component.append(ET.fromstring(ET.tostring(node, encoding="utf-8")))
    for url in source_root.findall("url"):
        component.append(ET.fromstring(ET.tostring(url, encoding="utf-8")))

    icon = ET.SubElement(component, "icon", type="cached", width="128", height="128")
    icon.text = f"{APP_ID}.png"
    stock = ET.SubElement(component, "icon", type="stock")
    stock.text = APP_ID

    shots = ET.SubElement(component, "screenshots")
    for filename, caption, default, width, height in SCREENSHOTS:
        attrs = {"type": "default"} if default else {}
        shot = ET.SubElement(shots, "screenshot", attrs)
        image = ET.SubElement(shot, "image", type="source", width=str(width), height=str(height))
        image.text = filename
        caption_el = ET.SubElement(shot, "caption")
        caption_el.text = caption

    xml = b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(catalog, encoding="utf-8")
    dest = xml_dir / f"{APP_ID}.xml.gz"
    dest.write_bytes(gzip.compress(xml, mtime=0))
    return dest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", required=True, help="Install prefix, usually /app")
    args = parser.parse_args(argv)
    compose(Path(args.prefix))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
