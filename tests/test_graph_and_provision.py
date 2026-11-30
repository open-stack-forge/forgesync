import pytest

from forgesync.graph import (
    ADMIN_CONSENT_NOTE,
    DriveInfo,
    GraphError,
    LibrarySelection,
    collect_drive_root,
    collect_libraries,
    collect_my_drives,
    collect_site_by_input,
    collect_sites,
    drive_type_from_root,
    explain_graph_error,
    identity_label_from_profile,
    parse_drives_payload,
    search_sites_path,
    sharepoint_relative_path,
    site_drives_path,
    site_lookup_path,
)
from forgesync.models import ConfigError, normalize_drive_type
from forgesync.oauth import parse_token_blob
from forgesync.provision import assemble_microsoft_accounts, onedrive_provision_commands
from forgesync.rclone_cmd import (
    build_authorize_command,
    build_bisync_command,
    build_drive_config_create,
    build_onedrive_config_create,
    parse_lsf_dirs,
    parse_rclone_version,
    redact_argv,
    version_is_supported,
)


class FakeGraph:
    def __init__(self, mapping):
        self.mapping = mapping

    def get_json(self, path):
        if path not in self.mapping:
            raise GraphError(404, "missing")
        return self.mapping[path]


def test_sharepoint_paths_follow_rclone_rules():
    assert sharepoint_relative_path("https://contoso.sharepoint.com/sites/mysite") == "/sites/mysite"
    assert sharepoint_relative_path("https://contoso.sharepoint.com/teams/ID") == "/teams/ID"
    assert sharepoint_relative_path("mysite") == "/sites/mysite"
    assert sharepoint_relative_path("sites/mysite") == "/sites/mysite"
    assert site_lookup_path("mysite") == "/sites/root:/sites/mysite"
    assert search_sites_path("Project Falcon") == "/sites?search=Project%20Falcon"
    assert site_drives_path("contoso.sharepoint.com,aaa,bbb") == "/sites/contoso.sharepoint.com,aaa,bbb/drives"


def test_drive_listings_merge_and_keep_business_type():
    payload = {
        "value": [
            {
                "id": "b!work",
                "name": "OneDrive",
                "driveType": "business",
                "webUrl": "https://contoso-my.sharepoint.com/personal/ada/Documents",
            }
        ]
    }
    drives = parse_drives_payload(payload)
    assert drives[0].drive_type == "business"
    client = FakeGraph(
        {
            "/me/drives": payload,
            "/me/drive": {
                "id": "b!extra",
                "name": "Personal",
                "driveType": "personal",
            },
        }
    )
    merged = collect_my_drives(client)
    assert [item.drive_id for item in merged] == ["b!work", "b!extra"]
    assert [item.drive_type for item in merged] == ["business", "personal"]


def test_site_search_and_library_listing():
    client = FakeGraph(
        {
            "/sites?search=Falcon": {
                "value": [
                    {
                        "id": "contoso.sharepoint.com,aaa,bbb",
                        "displayName": "Project Falcon",
                        "webUrl": "https://contoso.sharepoint.com/sites/falcon",
                    }
                ]
            },
            "/sites/root:/sites/falcon": {
                "id": "contoso.sharepoint.com,aaa,bbb",
                "name": "falcon",
                "webUrl": "https://contoso.sharepoint.com/sites/falcon",
            },
            "/sites/contoso.sharepoint.com,aaa,bbb/drives": {
                "value": [
                    {"id": "b!specs", "name": "Specifications", "driveType": "documentLibrary"},
                    {"id": "b!photos", "name": "Site photos", "driveType": "documentLibrary"},
                ]
            },
            "/drives/b!specs/root": {
                "name": "root",
                "webUrl": "https://contoso.sharepoint.com/sites/falcon/Specifications",
                "parentReference": {"driveType": "documentLibrary"},
            },
        }
    )
    sites = collect_sites(client, "Falcon")
    assert sites[0].name == "Project Falcon"
    looked_up = collect_site_by_input(client, "https://contoso.sharepoint.com/sites/falcon")
    assert looked_up.site_id == sites[0].site_id
    libraries = collect_libraries(client, sites[0].site_id)
    assert [item.drive_id for item in libraries] == ["b!specs", "b!photos"]
    assert drive_type_from_root(client.get_json("/drives/b!specs/root")) == "documentLibrary"
    root = collect_drive_root(client, "b!specs")
    assert root.drive_type == "documentLibrary"
    assert root.name == "Document library"


def test_admin_consent_message_is_attached_to_graph_denial():
    text = explain_graph_error(
        403,
        '{"error":{"code":"Authorization_RequestDenied","message":"Admin consent is required"}}',
    )
    assert "administrator" in text.lower() or "admin" in text.lower()
    assert "Sites.Read.All" in text
    assert ADMIN_CONSENT_NOTE.split(".")[0] in text
    assert identity_label_from_profile({"mail": "ada@contoso.com"}) == "ada@contoso.com"


def test_two_sharepoint_libraries_get_distinct_remotes_and_commands():
    identity = "a" * 32
    picks = [
        LibrarySelection(
            drive_id="b!specs",
            drive_type="documentLibrary",
            library_name="Specifications",
            site_id="contoso.sharepoint.com,aaa,bbb",
            site_name="Project Falcon",
            site_url="https://contoso.sharepoint.com/sites/falcon",
        ),
        LibrarySelection(
            drive_id="b!photos",
            drive_type="documentlibrary",
            library_name="Site photos",
            site_id="contoso.sharepoint.com,aaa,bbb",
            site_name="Project Falcon",
            site_url="https://contoso.sharepoint.com/sites/falcon",
        ),
    ]
    counter = iter(["1" * 32, "2" * 32])
    accounts = assemble_microsoft_accounts(
        identity_id=identity,
        picks=picks,
        names={},
        local_paths={"b!specs": "/data/specs", "b!photos": "/data/photos"},
        armed=True,
        id_factory=lambda: next(counter),
    )
    assert len(accounts) == 2
    assert accounts[0].remote != accounts[1].remote
    assert accounts[0].local_path != accounts[1].local_path
    assert {account.identity_id for account in accounts} == {identity}
    assert {account.drive_type for account in accounts} == {"documentLibrary"}
    token = '{"access_token":"secret-token","token_type":"Bearer"}'
    commands = onedrive_provision_commands("rclone", accounts, token)
    assert len(commands) == 2
    assert commands[0][commands[0].index("drive_id") + 1] == "b!specs"
    assert commands[1][commands[1].index("drive_id") + 1] == "b!photos"
    assert commands[0][commands[0].index("drive_type") + 1] == "documentLibrary"
    assert all(command[command.index("token") + 1] == token for command in commands)
    assert redact_argv(commands[0])[commands[0].index("token") + 1] == "***"
    with pytest.raises(ConfigError, match="own local folder"):
        assemble_microsoft_accounts(
            identity_id=identity,
            picks=picks,
            names={},
            local_paths={"b!specs": "/data/same", "b!photos": "/data/same"},
            armed=False,
            id_factory=lambda: "3" * 32,
        )


def test_business_personal_and_google_commands():
    business = build_onedrive_config_create(
        "rclone",
        "forgesync_onedrive_bbbbbbbb",
        '{"access_token":"t"}',
        drive_id="b!business",
        drive_type="business",
        tenant_url="https://contoso.sharepoint.com",
        client_id="app",
        client_secret="secret",
    )
    assert business[1:5] == ["config", "create", "forgesync_onedrive_bbbbbbbb", "onedrive"]
    assert business[business.index("drive_type") + 1] == "business"
    assert business[business.index("tenant_url") + 1] == "https://contoso.sharepoint.com"
    assert "documentLibrary" not in business
    personal = build_onedrive_config_create(
        "rclone",
        "forgesync_onedrive_aaaaaaaa",
        '{"access_token":"t"}',
        drive_id="drive-personal",
        drive_type="personal",
    )
    assert personal[personal.index("drive_type") + 1] == "personal"
    assert "tenant_url" not in personal
    with pytest.raises(ConfigError):
        build_onedrive_config_create(
            "rclone",
            "remote",
            "token",
            drive_id="b!x",
            drive_type="sharepoint-online",
        )
    google = build_drive_config_create("rclone", "forgesync_gdrive_cccccccc", '{"access_token":"t"}')
    assert google[4] == "drive"
    assert "--non-interactive" in google
    assert google[google.index("config_is_local") + 1] == "false"
    authorize = build_authorize_command("rclone", "onedrive", client_id="app", client_secret="secret")
    assert authorize[:3] == ["rclone", "authorize", "onedrive"]
    assert authorize[-1] == "--auth-no-open-browser"
    redacted = redact_argv(business)
    assert "secret" not in redacted
    assert normalize_drive_type(" document library ") == "documentLibrary"


def test_bisync_flags_depend_on_provider_and_resync():
    repair = build_bisync_command(
        "rclone",
        "/data/specs",
        "forgesync_onedrive_11111111",
        provider="onedrive",
        resync=True,
        workdir="/var/work",
    )
    assert "--resync-mode" in repair
    assert "newer" in repair
    assert "--conflict-resolve" not in repair
    assert "--drive-skip-gdocs" not in repair
    steady = build_bisync_command(
        "rclone",
        "/data/notes",
        "forgesync_gdrive_cccccccc",
        provider="drive",
        resync=False,
        workdir="/var/work",
        filters_file="/var/work/filters.txt",
    )
    assert "--drive-skip-gdocs" in steady
    assert steady[steady.index("--conflict-suffix") + 1] == "forgesync-local,forgesync-cloud"
    assert "--filters-file" in steady
    assert "--backup-dir1" not in steady
    sharepoint = build_bisync_command(
        "rclone",
        "/data/specs",
        "forgesync_onedrive_11111111",
        provider="onedrive",
        resync=False,
        workdir="/var/work",
        backup_dir1="/var/work/local-backup",
        backup_dir2="forgesync_onedrive_11111111:.forgesync-backup",
    )
    assert sharepoint[sharepoint.index("--backup-dir1") + 1] == "/var/work/local-backup"
    assert sharepoint[sharepoint.index("--backup-dir2") + 1] == "forgesync_onedrive_11111111:.forgesync-backup"
    assert isinstance(steady, list)


def test_token_paste_version_and_lsf():
    output = """
NOTICE: Waiting for code...
Paste the following into your remote machine --->
{"access_token":"abc","token_type":"Bearer","refresh_token":"def","expiry":"2026-01-01T00:00:00Z"}
<---End paste
"""
    blob = parse_token_blob(output)
    assert "abc" in blob and "\n" not in blob
    assert parse_rclone_version("rclone v1.65.2\n") == (1, 65, 2)
    assert not version_is_supported((1, 65, 2))
    assert version_is_supported((1, 66, 0))
    assert parse_lsf_dirs("Specifications/\nSite photos\n") == ["Specifications", "Site photos"]
