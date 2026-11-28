import json
import os
from pathlib import Path

import pytest

from forgesync.config import Store
from forgesync.models import (
    ConfigError,
    MicrosoftIdentity,
    SyncAccount,
    make_remote_name,
    normalize_drive_type,
)


IDENT = "a" * 32
ONE = "b" * 32
TWO = "c" * 32
GOOGLE = "d" * 32


def _identity() -> MicrosoftIdentity:
    return MicrosoftIdentity(id=IDENT, label="Ada at Contoso", anchor_remote=make_remote_name("onedrive", ONE))


def _microsoft(account_id: str, drive_id: str, drive_type: str, folder: str, **extra) -> SyncAccount:
    return SyncAccount(
        id=account_id,
        name=extra.pop("name", "Library"),
        provider="onedrive",
        remote=make_remote_name("onedrive", account_id),
        local_path=folder,
        drive_type=drive_type,
        drive_id=drive_id,
        identity_id=IDENT,
        **extra,
    )


def test_round_trip_keeps_business_and_sharepoint_libraries(tmp_path: Path):
    store = Store(tmp_path)
    store.add_identity(_identity(), save=False)
    personal = _microsoft(ONE, "b!personal", "personal", str(tmp_path / "personal"), name="Personal files")
    library = _microsoft(
        TWO,
        "b!library",
        "documentLibrary",
        str(tmp_path / "library"),
        name="Falcon library",
        site_id="contoso.sharepoint.com,aaa,bbb",
        site_name="Project Falcon",
        site_url="https://contoso.sharepoint.com/sites/falcon",
        library_name="Specifications",
        sync_entire_drive=False,
        selected_paths=["Specifications", "Site photos"],
    )
    google = SyncAccount(
        id=GOOGLE,
        name="Field notes",
        provider="drive",
        remote=make_remote_name("drive", GOOGLE),
        local_path=str(tmp_path / "notes"),
    )
    store.add_account(personal, save=False)
    store.add_account(library, save=False)
    store.add_account(google)
    loaded = Store(tmp_path)
    loaded.load()
    by_id = {account.id: account for account in loaded.accounts}
    assert by_id[ONE].drive_type == "personal"
    assert by_id[TWO].drive_type == "documentLibrary"
    assert by_id[TWO].drive_id == "b!library"
    assert by_id[TWO].selected_paths == ["Specifications", "Site photos"]
    assert by_id[TWO].identity_id == IDENT
    assert by_id[GOOGLE].provider == "drive"
    assert loaded.identity(IDENT).label == "Ada at Contoso"
    assert (tmp_path / "config.json").stat().st_mode & 0o777 == 0o600
    assert tmp_path.stat().st_mode & 0o777 == 0o700
    saved = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert "access_token" not in json.dumps(saved)


def test_duplicate_drive_and_folder_are_rejected(tmp_path: Path):
    store = Store(tmp_path)
    store.add_identity(_identity(), save=False)
    store.add_account(_microsoft(ONE, "b!same", "business", str(tmp_path / "one"), name="Work"))
    with pytest.raises(ConfigError, match="already set up"):
        store.add_account(_microsoft(TWO, "b!same", "business", str(tmp_path / "two"), name="Work again"))
    with pytest.raises(ConfigError, match="local folder"):
        store.add_account(
            _microsoft("e" * 32, "b!other", "business", str(tmp_path / "one"), name="Other")
        )


def test_remove_account_drops_unused_identity(tmp_path: Path):
    store = Store(tmp_path)
    store.add_identity(_identity(), save=False)
    store.add_account(_microsoft(ONE, "b!personal", "personal", str(tmp_path / "personal"), name="Personal"))
    store.remove_account(ONE)
    assert store.accounts == []
    assert store.identities == []


def test_corrupt_file_and_bad_drive_type(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ConfigError, match="JSON"):
        Store(tmp_path).load()
    with pytest.raises(ConfigError):
        normalize_drive_type("archive")


def test_remote_subpath_rejects_parent_segments():
    from forgesync.models import normalize_remote_subpath

    assert normalize_remote_subpath("/Work/Active/") == "Work/Active"
    with pytest.raises(ConfigError):
        normalize_remote_subpath("Work/../Secret")


def test_interval_bounds():
    from forgesync.models import normalize_interval

    assert normalize_interval(15) == 15
    with pytest.raises(ConfigError):
        normalize_interval(0)
