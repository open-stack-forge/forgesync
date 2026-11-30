# ForgeSync

ForgeSync is a free, open-source Linux desktop app that keeps a local folder in step with Google Drive, OneDrive, or a SharePoint document library. It is a two-way sync client: edits on either side are copied to the other. The window is a PySide6 (Qt) application. Sign-in is native OAuth in ForgeSync (rclone's public client IDs, PKCE, loopback on `127.0.0.1:53682`). File transfer uses [rclone](https://rclone.org/) via `librclone` (`RcloneRPC`), with the rclone binary as a fallback. Maintainer: Open Stack Forge \<info@openstackforge.ca\>.

The screenshots below are rendered offscreen with sample accounts, not a live cloud. Light and dark are both built in, and Preferences can follow the system theme.

![ForgeSync in the light theme](docs/screenshot-light.png)

![ForgeSync in the dark theme](docs/screenshot-dark.png)

## Features

- Add and remove more than one account.
- Google Drive, OneDrive Personal, OneDrive for Business (work or school), and SharePoint document libraries.
- After a Microsoft sign-in, choose your own OneDrive or a SharePoint site. Search for the site by name or paste its URL, then pick one or more libraries. Each library is its own sync entry, with its own local folder, `drive_id`, and `drive_type` (`personal`, `business`, or `documentLibrary`).
- A folder tree with checkboxes. Leave “Sync the entire drive” on, or turn it off and check the remote folders to include.
- Instant sync, on by default. A filesystem watch debounces local edits (3 seconds, adjustable from 2 to 5) and ignores rclone partial files plus common editor backups (`~`, vim swap, Word/LibreOffice locks). The cloud side is polled on a short interval (60 seconds by default). Turn this off to use only the slower interval.
- Manual sync, plus that slower repeating sync (15 minutes) when instant sync is off.
- If a change arrives while that account is already syncing, ForgeSync keeps a single follow-up run instead of starting a second one.
- Conflicts are kept as two copies and listed in the window. The other copy’s name ends with `forgesync-local` or `forgesync-cloud`.
- A system tray menu with status, recent activity, pause or resume, opening a local folder, and quit.
- An activity feed with marks and relative times.
- Light, dark, and follow-system themes. The sun/moon control is in the header, and the same choice is in Preferences.
- Settings in `~/.config/forgesync` (or `$XDG_CONFIG_HOME/forgesync`). Sign-in and launcher events go to `~/.local/state/forgesync/forgesync.log` (or `$XDG_STATE_HOME/forgesync`). The Flatpak writes that log under the sandbox home (`~/.var/app/ca.openstackforge.ForgeSync/`).
- A login autostart entry when you ask for one.
- A Conflicts tab for each account. Each row shows the path, both copies’ size and modified time, a text preview, a hex dump for binary files, and a thumbnail for images. Keep mine or Keep cloud replaces the original name even if that file is still there. Keep both restores your copy and names the cloud copy `.kept-cloud` (or `.kept-cloud-1` if that name is taken). Merge as text writes both copies into the original with conflict markers. Resolving updates the files and starts a sync. A count badge appears on the account and on the tray icon.
- A clear message, with an install command, when rclone is missing or older than 1.66. The `.deb`, `.rpm`, and Flatpak ship rclone 1.76.0 as `librclone.so`, with the static binary as a fallback. Add account shows an error dialog (and the log path) on any exception.

## Requirements

- Linux desktop with Python 3.10 or newer.
- rclone **1.66 or newer**, or the bundled `librclone.so`. Two-way sync and the conflict-copy flags need that version.
- A browser for the HTTPS Google or Microsoft sign-in page.
- A desktop tray (StatusNotifier / AppIndicator) if you want the tray icon. The window still works without one.

PySide6 is installed with ForgeSync. Packaged builds embed librclone; a source checkout can use rclone on `PATH`.

## Install

```bash
git clone https://github.com/open-stack-forge/forgesync.git
cd forgesync
./scripts/install.sh
```

The script installs the Python package for your user and copies the desktop entry and icon into `~/.local`. `~/.local/bin` needs to be on `PATH`.

You can also install the Python package alone:

```bash
python3 -m pip install --user .
```

### .deb and .rpm

`packaging/build-packages.sh` builds installable packages with [nfpm](https://nfpm.goreleaser.com/). The app and its Python libraries, including PySide6 and watchdog, are installed under `/opt/forgesync`, together with rclone 1.76.0 as `librclone.so` and the official static binary as a fallback. `/usr/bin/forgesync` puts that binary first on `PATH` and points `FORGESYNC_LIBRCLONE` at the `.so`. The desktop entry and icon land in the usual `/usr/share` locations. A distribution copy of rclone is only recommended, so an older package such as Ubuntu 24.04’s rclone 1.60 is not required and is not used while the bundled library or binary is present.

```bash
bash packaging/build-packages.sh
sudo apt install ./dist-packages/forgesync_*_amd64.deb
# or
sudo dnf install ./dist-packages/forgesync-*.rpm
```

GitHub Actions builds the same packages on every push for x86_64 and aarch64 and uploads them as `forgesync-packages-x86_64` and `forgesync-packages-aarch64`. Those workflows do not publish a release.

### Flatpak

`packaging/ca.openstackforge.ForgeSync.yml` builds app id `ca.openstackforge.ForgeSync` on the KDE 6.11 runtime and the PySide BaseApp, so Qt and PySide6 are not copied into the bundle a second time. CI builds `librclone.so` for x86_64 and aarch64 and installs it at `/app/lib/librclone.so`. The official rclone 1.76.0 static zip (pinned by sha256) remains as a fallback at `/app/bin/rclone`. The flatpak workflow builds a `.flatpak` bundle on both architectures and uploads them as `forgesync-flatpak-x86_64` and `forgesync-flatpak-aarch64`. It is not published to Flathub.

The sandbox uses host filesystem access, including `/mnt`, `/media`, and `/run/media`, so a chosen sync folder can sit on an external disk. Sync folders are ordinary directories, and the file watch uses inotify on those directories, so the app needs real filesystem access rather than a portal that only lends one file. `~/.config/forgesync` and `~/.config/rclone` stay on disk. Sign-in is native OAuth: ForgeSync opens the Google or Microsoft HTTPS page with `QDesktopServices.openUrl`, then `gio open` / `xdg-open` through `org.freedesktop.portal.OpenURI`, and always shows a copyable link. A loopback server on `127.0.0.1:53682` (rclone's registered redirect) receives the code. The sandbox shares the network namespace so that redirect reaches the app. Qt reads the system theme through `org.freedesktop.portal.Settings` when a session bus is present, and skips that query when it is not (for example under `QT_QPA_PLATFORM=offscreen`). The tray talks to `org.kde.StatusNotifierWatcher`. Light and dark screenshots are bundled in the AppStream catalog so software centers can show them without a public image URL.

A source checkout that is not packaged still expects rclone on `PATH`. Examples:

```bash
sudo apt install rclone      # Debian, Ubuntu, and derivatives
sudo dnf install rclone      # Fedora
sudo pacman -S rclone        # Arch Linux
```

Or follow https://rclone.org/install/ . Check with `rclone version`.

## Usage

Start ForgeSync from the application menu or with `forgesync`. `forgesync --minimized` starts in the tray when the desktop has one. Closing the window hides it while the tray is running; Quit in the tray menu exits.

1. Choose **Add account**.
2. Pick **Google Drive** or **Microsoft OneDrive and SharePoint**.
3. Choose a display name and a local folder. The folder is created when a sync starts. ForgeSync does not delete that folder when you remove the account.
4. Sign in. ForgeSync opens the Google or Microsoft HTTPS page in the browser (`QDesktopServices.openUrl`, then `gio open` / `xdg-open`). The sign-in link is always shown so you can copy it if the browser does not appear. A loopback server on `127.0.0.1:53682` receives the redirect. Closing the dialog or quitting the app stops that server. If the port is already in use, ForgeSync offers to stop a leftover rclone authorize process. You can still paste a JSON token if you already have one. Any exception shows an error dialog with the log path.
5. For Microsoft, choose **My OneDrive** or **A SharePoint site**.
   - My OneDrive lists personal and work drives for that sign-in.
   - A SharePoint site can be found by name or by pasting a URL such as `https://contoso.sharepoint.com/sites/example`. Then pick one or more libraries. Each checked library gets its own local folder.
   - If listing fails, paste a drive ID and choose `personal`, `business`, or `documentLibrary`. An optional tenant URL is there for the non-admin business setup described in the rclone OneDrive docs.
6. Leave **Run the first sync after adding** checked, or press **Sync now** later. Until that first run, neither the watcher nor the cloud poll syncs the account.
7. On **Folders**, turn off **Sync the entire drive** to check individual remote folders. A checked folder includes everything inside it. Changing the selection after the first successful sync requires a baseline repair on the next run.
8. **Pause syncing** stops new runs and asks a running rclone process to stop. **Resume syncing** allows them again. An account can also be paused on its own from **Settings**.

Preferences hold the theme, instant sync, the cloud poll (15–3600 seconds), the local debounce (2–5 seconds), the slow interval (1–1440 minutes), launch at login, an explicit rclone path, an optional bandwidth limit, and optional Google or Microsoft OAuth client credentials.

OAuth refresh tokens stay in rclone’s own config (`~/.config/rclone/rclone.conf`). ForgeSync’s config stores account names, folders, drive ids, and drive types, not the access token.

## How sync works

The first successful run, and any **Repair baseline**, uses `rclone bisync --resync-mode newer`. Files that exist on only one side are copied to the other. Where the same path differs on both sides, the newer file replaces the older one. Conflict renaming is not used during that repair.

Later runs omit the repair flag. If a file changed on both sides since the previous run, rclone keeps both copies. With ForgeSync’s settings the names end in `.forgesync-local` (the local copy) and `.forgesync-cloud` (the cloud copy). The Conflicts tab lists those pairs. Keep mine or Keep cloud puts that copy back under the original name, replacing the file if it is still there, and deletes the other copy. Keep both restores the local copy and renames the cloud copy to end with `.kept-cloud`, or `.kept-cloud-1` if that name is already used. Merge as text writes both copies into the original file with `<<<<<<< Local` / `>>>>>>> Cloud` markers. Binary files cannot be merged that way; use Keep mine, Keep cloud, or Keep both. A resolution starts another sync so the choice is copied to the cloud.

Selective folders are passed to bisync with a filters file under `~/.config/forgesync/work/<account>/`. rclone requires a repair run when that filter set changes, so that a narrower selection is not mistaken for a mass delete.

Google Drive sync passes `--drive-skip-gdocs`, so Docs, Sheets, and Slides are left out. They are not ordinary files.

SharePoint libraries pass `--backup-dir1` (a folder under `~/.config/forgesync/work/<account>/local-backup`) and `--backup-dir2` (`<remote>:.forgesync-backup`). That is rclone’s workaround when SharePoint returns “item not found” while replacing some Office files. The remote backup folder is excluded from the sync with a filter rule.

Instant sync uses a local watch (inotify where the kernel provides it) and a short `rclone bisync` poll for the cloud. Drive, OneDrive, and SharePoint do not share one push API through rclone, so cloud edits show up on the poll interval rather than the instant they happen. A change that arrives while that account’s bisync is already running is kept as one follow-up. Writes made by that follow-up do not schedule another run, which stops a loop. Edits made during the follow-up itself wait for the next poll. rclone temporary names ending in `.partial`, paths under `.rclone`, and common editor backups do not start a sync.

## Work and school tenants

Many Microsoft 365 tenants block a third-party application until an administrator grants consent. Searching SharePoint sites needs the Microsoft Graph permission **Sites.Read.All**. OneDrive for Business can also fail until an admin approves the application, especially when ForgeSync is using rclone’s shared client id or an unverified publisher.

What you can do:

- Ask a tenant admin to grant consent for the application, including `Sites.Read.All` if you need site search.
- Register an application in your own tenant (see the rclone OneDrive documentation), then put its client id and secret in Preferences or in the add-account form. A single-tenant registration often needs the tenant’s authorize and token URLs; v1 stores the client id and secret and otherwise uses rclone’s default endpoints.
- If you already know the library’s drive id, paste it and set the drive type to `business` or `documentLibrary`. rclone can also use a SharePoint tenant URL to reach a business drive without Graph admin consent; that URL has an optional field in the add-account form.

A personal Microsoft account does not go through this tenant approval step.

## Develop

```bash
python3 -m pip install -e ".[dev]"
QT_QPA_PLATFORM=offscreen pytest
```

The tests cover configuration, Microsoft drive types, SharePoint path and command building, bisync arguments, log parsing, the scheduler, instant-sync debounce and follow-up, a real folder watch, themes, and an offscreen window. They do not sign in to Google or Microsoft.

Git commits in this repository use Open Stack Forge \<info@openstackforge.ca\>.

Regenerate the sample screenshot with:

```bash
QT_QPA_PLATFORM=offscreen python3 scripts/render_screenshot.py
```

## License

MIT. See [LICENSE](LICENSE). Maintainer: Open Stack Forge \<info@openstackforge.ca\>.

rclone, PySide6, shiboken6, Qt, and watchdog are separate projects. The `.deb`, `.rpm`, and Flatpak ship copies of them. Their copyright notices, licences, and notes on replacing the dynamically linked Qt/PySide6 libraries are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Packaged installs put that file in `/usr/share/doc/forgesync` and `/opt/forgesync/share/doc`, or `/app/share/doc/forgesync` in the Flatpak. Full Apache, LGPL, and GPL texts are in [THIRD_PARTY_LICENSES](THIRD_PARTY_LICENSES/).

## Known limits

- This is a folder copy, not a network drive. Files take local disk space.
- Cloud changes are polled (60 seconds by default), not pushed. One bisync runs at a time. A second trigger for the same account becomes a single follow-up.
- Local edits during that follow-up wait for the next poll. The watch ignores rclone partial files and common editor backups; an unusual lock file name can still start a sync.
- The first sync and every repair can overwrite the older of two differing copies. Read the repair prompt before using it on a folder that already has different files on each side.
- Pause terminates the running rclone process. A file that was mid-copy is retried later. An interrupted first baseline may need **Repair baseline**.
- Each SharePoint library is a separate rclone remote with its own copy of the refresh token. Microsoft sometimes rotates refresh tokens, so signing in again may be required on the other libraries from that account.
- Changing which folders are included forces a baseline repair. That is rclone’s protection against treating excluded files as deletions.
- Google’s shared OAuth client used by rclone was scheduled to stop working during 2026. If Google sign-in fails, create your own OAuth client and set the id and secret in Preferences. The same applies if a tenant rejects rclone’s shared Microsoft client.
- The tray icon depends on the desktop session. Some Wayland setups do not show a tray.
- Google Docs, Sheets, and Slides are skipped.
- SharePoint can still return “item not found” for some Office files after rclone has moved the previous copy into `.forgesync-backup`. That leftover is a Microsoft service behavior.
- The `.deb` and `.rpm` vendor Python libraries and an rclone binary for the architecture they were built on. A package built on x86_64 does not run on aarch64; CI builds both. Ubuntu 22.04 and 24.04 and Fedora 39 or newer are the intended targets, with Python 3.10 or newer already installed.
- The Flatpak grants host filesystem access so sync folders can live outside the home directory, including removable disks. The bundle does not include the KDE runtime; installing it still downloads that runtime.
- Personal Vault, Files On-Demand placeholders, sensitivity labels, and shared-drive pickers beyond the drive id you select are not specially handled.
- Continuous integration does not connect to Google or Microsoft. Live sign-in should be checked on a machine with a browser.
