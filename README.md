<img src="xbox_media_drive/icon.svg" width="64" height="64" alt="">

# Xbox Media Drive Helper

A Linux and macOS desktop app and CLI for preparing an **existing NTFS media volume** for Xbox One apps and restoring its original permissions. It changes NTFS access control lists, keeps file contents, and saves a recovery journal on your computer. The permission workflow does not format, repartition, or change MBR/GPT signatures. The optional [game drive mode](#game-drive-mode-switching-between-xbox-game-storage-and-pc-readable) changes only the two-byte boot signature, and only when you run it.

**Status:** working source release; tested on macOS with disposable NTFS images, and on a physical USB drive used by a Dev Mode UWP app on Xbox. Linux runtime behavior still needs validation. The game drive mode is community-documented and untested on real hardware here. The CI workflow covers Linux and macOS but has not been run here. Keep a separate backup of irreplaceable files: an ACL journal is not a backup of file data or damaged filesystem metadata.

## What “Xbox media drive” means

For media, the drive remains ordinary NTFS and remains readable by PCs. If the Xbox asks how to use the drive when you connect it, choose **Use for Media**, not **Format storage device**: formatting erases the drive and turns it into encrypted game storage. The Xbox asks only about drives it could use for games (128 GB or more on USB 3.0); it uses smaller drives for media without asking. In testing, apps saw only the first media USB drive, as `E:`. The unusual disk signature used by game-storage drives is outside the permission workflow: an Xbox game drive is not a media volume to prepare in place. Switching that signature is a separate whole-disk operation, described in [Game drive mode](#game-drive-mode-switching-between-xbox-game-storage-and-pc-readable). [Seagate's Xbox One instructions](https://www.seagate.com/gb/en/support/kb/game-drive-for-xbox-one-setup-and-troubleshooting-006199en/) distinguish media use from the console's game-storage formatting.

**NTFS is required.** Xbox apps run in Windows' UWP AppContainer sandbox. Before such an app may open a file on the drive by path, as Dev Mode ports and emulators commonly do with Win32 or C calls (`CreateFile`, `fopen`) on `E:\`, Windows checks the file's permissions for the two grants described below. exFAT and FAT32 volumes have no file permissions, so there is nothing to grant and the app is refused: on an Xbox One X in Developer Mode, a UWP app opening files this way got `ERROR_ACCESS_DENIED` (Win32 error 5) on both exFAT and FAT32, and worked on a prepared NTFS drive. This is a restriction on sandboxed apps, not on the filesystems themselves: desktop Windows programs outside the sandbox read exFAT and FAT32 normally. The tool says when a volume is exFAT or FAT32 and makes no changes; back up its files, reformat it as NTFS, copy them back, then prepare it. Apps that instead go through Windows' brokered removable-storage API don't open files by path, but that API is limited to the file types an app declares in its manifest, so it is no substitute for ports that load arbitrary data files (see the [feasibility notes](docs/xbox-uwp.md)). macOS may list an exFAT partition as "Windows_NTFS" because MBR uses one partition type code for both.

The first grant is to **ALL APPLICATION PACKAGES**, SID `S-1-15-2-1`, which stands for the sandboxed app. This tool adds that grant to the volume root and every existing user file/directory, with object/container inheritance on directories. Windows permits only the access granted to both the app and its user account (see Microsoft's [Launch an AppContainer](https://learn.microsoft.com/en-us/windows/win32/secauthz/implementing-an-appcontainer)), so the tool also makes the second grant, to **Authenticated Users**, SID `S-1-5-11`, which stands for the app's user account, with the same access. This user-side grant is skipped where Everyone or Authenticated Users already supplies the access and directory inheritance, as on drives formatted in Windows. It preserves other ACEs, ownership and audit ACLs. The default **Modify** grant includes read, write, execute and delete; **Full control** additionally permits changing permissions and ownership. These grants include other packaged apps and users, not one particular Xbox app. On Xbox, a Dev Mode UWP app that couldn't use a drive granting only ALL APPLICATION PACKAGES worked once the user-side grant was added. See also Microsoft's [AppContainer security model](https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation), [DACL behavior](https://learn.microsoft.com/en-us/windows/win32/secauthz/dacls-and-aces), and the existing [Windows Xbox permission tool](https://github.com/YTReviveMe/Xbox-UWP-Permission-Tool).

Drives prepared with an earlier version should be inspected and prepared again with a **new journal** to add any missing user-side access. Keep both journals; restore multiple journals newest first.

ACLs cannot override an app's own sandbox/capabilities, unsupported codecs, EFS encryption, a file's read-only attribute, or console/USB compatibility. Preparing permissions is not proof of compatibility with every UWP app. Microsoft documents [removable-storage capability requirements](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/app-capability-declarations).

## Xbox One / UWP feasibility

There is no Xbox UWP build of the preparation/restoration tool. A normal sandboxed app cannot reliably prepare a drive whose existing permissions deny that app access: changing its DACL requires ownership or `WRITE_DAC`, and ordinary file read/write access does not include that right. Microsoft also lists `broadFileSystemAccess` as unsupported on Xbox. This is a permission bootstrap problem, not a need to change the MBR.

Windows does expose ACL APIs to UWP, so an already-authorized app may be able to edit permissions on objects for which it has the required rights. That is a narrower case than preparing an arbitrary existing NTFS drive. The default **Modify** grant made by this tool deliberately does not include `WRITE_DAC`. A **Full control** grant includes it, but does not establish that a particular Xbox app or console build supports the complete operation.

Preparation and restoration therefore remain host-side operations on Linux/macOS. A console companion could check access to already-accessible content, but such a check would not repair missing permissions or prove access for other apps. See the [feasibility findings and Microsoft references](docs/xbox-uwp.md). No such console tool was built or tested; the Xbox testing recorded there concerns drives prepared on a computer.

## Install

### macOS application

A self-contained **Universal** app for **macOS 15.8 or later** is built in `dist/macos/` as `Xbox-Media-Drive-Helper-<version>-universal.dmg` (see [Building the installers](#building-the-installers)). It runs natively on both Apple silicon (M-series Macs) and Intel Macs. It is universal because macOS 27 warns about Intel-only apps, and macOS 28 won't open them on Apple silicon.

Open the disk image, drag **Xbox Media Drive Helper.app** to **Applications**, then launch the installed copy. Python, Qt and NTFS-3G are bundled; no Python, Homebrew or FUSE installation is needed on those Macs. The CLI is also included inside the app. See [macOS packaging and verification](docs/macos-app.md).

The local builds are ad-hoc signed, not Apple notarized. If macOS blocks the first launch, use **System Settings → Privacy & Security → Open Anyway** after attempting to open the installed app. [Apple's instructions](https://support.apple.com/guide/mac-help/open-a-mac-app-from-an-unknown-developer-mh40616/mac)

Disk operations also need **Full Disk Access** (System Settings → Privacy & Security → Full Disk Access → Xbox Media Drive Helper), then a relaunch. Without it macOS blocks raw drive access even for the administrator helper; the app warns at launch when access is missing and offers to open that pane. Because builds are ad-hoc signed, re-enable the setting after installing a new build.

The bundle minimum OS and every bundled Mach-O deployment target are checked against 15.8. Runtime checks are performed on the available build Mac; this is not a claim of testing on macOS 15.8 itself. Verification reports for the universal build accompany it.

### Linux AppImage

A self-contained build for Linux, `Xbox-Media-Drive-Helper-<version>-<arch>.AppImage`, bundles Python, Qt, NTFS-3G and the ntfsck filesystem checker, so nothing else needs installing besides FUSE. It is built on Ubuntu 22.04 and runs on distributions with a glibc at least that new. For now, download it from the `linux-appimage` artifact of the latest successful **Checks** run on GitHub, or [build it yourself](#building-the-installers).

```sh
chmod +x Xbox-Media-Drive-Helper-*.AppImage
./Xbox-Media-Drive-Helper-*.AppImage
```

- **FUSE.** AppImages mount themselves with FUSE, which most desktop distributions already include. Where it is missing, install `fuse3`, or run with `--appimage-extract-and-run` to skip FUSE. In an X11 session, Qt also needs the system's `libxcb-cursor0` (`xcb-util-cursor` on some distributions); Wayland sessions don't. The CLI is included: `./Xbox-Media-Drive-Helper-*.AppImage --cli doctor`.
- **Authorization.** Disk operations go through `pkexec`, so a PolicyKit authentication agent must be running (any desktop session has one), and it asks for authorization on each operation.
- **Trust.** Authorizing it lets that `.AppImage` file run as root: the app starts the file itself, not a copy inside the user-owned FUSE mount, which root cannot read. Keep the file somewhere only you control, such as a directory in your home folder that other users and programs cannot write to. This is the same trust as running a source install with `sudo`.
- **KDE Plasma.** **Options ▸ Show in KDE's Disks & Devices** adds "Open in Xbox Media Drive Helper" for NTFS drives to Plasma's Disks & Devices menu; it opens the app with that drive selected, and does not mount the drive, so you can inspect a drive before mounting it (see "journal left open" below). The entry records this `.AppImage` file's path, so if you move the file, open the app once from its new location to update it. The first time, Plasma needs a restart (log out and back in, or `systemctl --user restart plasma-plasmashell`) before it shows the entry, because it only watches the folder if it existed at startup. Turn the option off to remove the entry, and do so before deleting the `.AppImage`, or the entry stays behind and does nothing.

`packaging/linux/install.sh` is for source installs; an AppImage needs no installation. The script also adds the Disks & Devices entry, and `xbox-media-drive-gui --device /dev/sdX1` selects a drive on its own.

### From source / Linux

Requirements: Python 3.9+, Linux or macOS, and NTFS-3G's shared library. The GUI uses PySide6. Disk access is offline through the library; **FUSE, macFUSE and a mounted NTFS write driver are not required**.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[gui]'
```

For just the CLI, install `-e .` instead. All commands below assume the project directory is your working directory.

On Debian/Ubuntu, an installed `ntfs-3g` package normally provides the runtime library:

```sh
sudo apt-get install ntfs-3g
.venv/bin/xbox-media-drive doctor
```

For macOS, or to use the same tested library on Linux, build a project-local copy. The script downloads **NTFS-3G 2026.9.28** from Tuxera, or from the Linux From Scratch mirror if Tuxera refuses the download, verifies its pinned SHA-256 digest, and installs the library and NTFS image tools in `.native/`. It requires no root access and makes no changes to disks. It needs a C compiler, `make`, `pkg-config` and `curl`.

```sh
# macOS prerequisites: install Xcode Command Line Tools if needed, then:
brew install pkgconf

# Debian/Ubuntu build prerequisites instead (python3-venv is also what `python3 -m venv` above needs):
# sudo apt-get install build-essential pkg-config curl python3-venv

.venv/bin/python scripts/build-native.py
.venv/bin/xbox-media-drive doctor
```

Use `--library /absolute/path/to/libntfs-3g.dylib` (macOS) or `.so` (Linux) before the subcommand to choose another trusted library. The GUI has an equivalent field. System libraries and a project-local `.native/lib` are detected automatically. Native code loaded as root must come from a trusted installation.

## Desktop app

```sh
.venv/bin/xbox-media-drive-gui
# or: .venv/bin/xbox-media-drive gui
```

The window shows the version next to the title; the **About** button (on macOS also the app menu) shows the version, license and a link to the source code.

1. Select the external NTFS partition, or open a raw NTFS volume image to add it to the list.
2. Click **Unmount** in the app (inspecting a mounted volume also offers to). Don't use **Eject** in Finder or your Linux file manager (Dolphin calls it **Safely Remove**): that disconnects the drive. If you already ejected it there, unplug and reconnect it, then click **Refresh drives**.
   On Linux, use **Mount Read-Only** to browse and copy files off without changing them, then click **Unmount** before other actions.
3. Click **Inspect permissions** (read-only).
4. Click **Prepare for Xbox**, save a new recovery journal on your computer, and confirm the displayed target.
5. If you copy files to the drive from macOS or Linux after preparing it, Inspect again, then click **Prepare for Xbox** again and choose **Add to Existing Journal** (recommended), selecting the journal from step 4. Files created on Windows inherit the grant and need no extra step.
6. When complete, connect it to Xbox. If it asks how to use the drive, choose **Use for Media**, not **Format storage device**.
7. To reverse the operation, reconnect the drive, click **Unmount**, open **Restore permissions**, and select the journal.

The UI stays unprivileged. macOS shows its standard administrator prompt for the separate CLI helper. Linux uses `pkexec` and needs a working PolicyKit authentication agent; install your distribution's polkit package if necessary. If graphical authorization is unavailable, use the CLI with `sudo`. NTFS-3G requires UID 0 even for image-file inspections. Journals created by the helper are root-owned, mode `0600`; restore through the app or inspect/copy them with `sudo`.

On Linux, `packaging/linux/install.sh` adds a launcher entry and the icon for your user (no root needed); run it after installing the app.

## CLI

List external volumes without root:

```sh
.venv/bin/xbox-media-drive list
```

Select a **partition**, e.g. `/dev/sdb1` on Linux or `/dev/disk4s1` on macOS. Replace the examples with your actual NTFS partition. Unmount it without disconnecting the disk:

```sh
# Linux example
udisksctl unmount -b /dev/sdb1

# macOS example
diskutil unmount /dev/disk4s1
```

Inspect, then prepare:

```sh
sudo .venv/bin/xbox-media-drive inspect /dev/disk4s1
sudo .venv/bin/xbox-media-drive prepare /dev/disk4s1 --backup "$PWD/media-original.sqlite"
```

After copying files to the drive from macOS or Linux, inspect and prepare again, appending to the same journal so one journal restores everything:

```sh
sudo .venv/bin/xbox-media-drive prepare /dev/disk4s1 --append --backup "$PWD/media-original.sqlite"
```

To restore the recorded permissions after the initial preparation and any appends:

```sh
sudo .venv/bin/xbox-media-drive restore /dev/disk4s1 --backup "$PWD/media-original.sqlite"
```

On Linux, if [ntfsck](https://github.com/ntfsprogs-plus/ntfsprogs-plus) is installed (`sudo apt install ntfsprogs-plus` on Debian and Ubuntu) or you use the AppImage, which includes one, `check` runs a read-only filesystem check on the unmounted partition and exits `3` if it finds problems. See [Preservation and recovery](#preservation-and-recovery) for what it runs and its limits.

```sh
sudo .venv/bin/xbox-media-drive check /dev/sdb1
```

After a read-only `chkdsk X:` on Windows finds no problems, clear a flag that remains set:

```sh
sudo .venv/bin/xbox-media-drive clear-dirty /dev/disk4s1
```

Writes require typing the target path, or explicit `--yes` for automation. Without `--append`, the journal must be a **new file**; an existing journal is never overwritten. `--append` instead adds the new objects to an existing journal for the same drive, provided it has not been used for restoration. Both operations verify every changed descriptor. `--access full` selects Full control for apps that need it. `prepare --expect-volume SHA256` requires the `boot_sha256` returned by an earlier inspection; the GUI always supplies it to detect a swapped drive or a reused device path.

```sh
sudo .venv/bin/xbox-media-drive --json inspect /dev/sdb1
sudo .venv/bin/xbox-media-drive --json prepare /dev/sdb1 --backup /home/me/media.sqlite --yes
sudo .venv/bin/xbox-media-drive journal /home/me/media.sqlite
```

`--json` writes one result object to stdout; native diagnostics and progress go to stderr. Exit codes: `0` success; `1` failure; `2` invalid arguments; `3` inspection blockers, an incomplete restore or problems found by `check`; `130` interruption. Library discovery failures explain how to install or select the dependency.

## Game drive mode (switching between Xbox game storage and PC-readable)

This is a separate whole-disk operation. It does not prepare or restore permissions, and preparing or restoring permissions does not change the signature. It toggles the two-byte boot signature at bytes 510:512 of a GPT+NTFS disk's first sector:

- **Standard `55AA`** (`--set media`): PC-readable NTFS, used with **Use for Media** on Xbox.
- **Xbox `99CC`** (`--set game`): Xbox game storage.

The change is reversible in both directions and leaves files untouched. Encrypted game packages are only visible and copyable in media mode.

In the desktop app, select the drive, open **Game drive mode**, and click **Check drive mode**. The action offers the opposite mode, unmounts the whole disk if needed, and asks where to save a new boot sector backup. **Restore boot sector from backup…** returns to the mode saved in that backup. The “formatted by an Xbox” hint reflects the disk layout; it is not proof of console compatibility.

Requirements and cautions:

- **Whole disk.** Use the disk device (`/dev/disk4`), not a partition (`/dev/disk4s1`). Unmount every volume on it first: `diskutil unmountDisk /dev/disk4` on macOS.
- **Root.** The helper writes the sector as root. On macOS, raw disk access also needs **Full Disk Access** (see [Install](#macos-application)).
- **Backup.** Each change first saves the original 512-byte sector durably to the file given by `--backup`. The tool never overwrites an existing backup. Keep it: `--restore` needs it to put the original sector back.
- **Reconnect.** After a change, unplug the drive and plug it back in before using it on Xbox or a PC.
- **macOS.** If macOS reports that the disk is not readable, click **Ignore**.
- **Formatting risk.** Setting `99CC` on a drive that was not formatted by an Xbox may make the console offer to format it, which erases all data on the drive.

```sh
# Show the current signature (whole disk, read-only)
sudo .venv/bin/xbox-media-drive mode /dev/disk4

# Unmount every volume on the disk without ejecting it
diskutil unmountDisk /dev/disk4

# Set media mode (55AA), saving the original sector first
sudo .venv/bin/xbox-media-drive mode /dev/disk4 --set media --backup "$PWD/xbox-original.mbr"

# Set game mode (99CC), saving the original sector first
sudo .venv/bin/xbox-media-drive mode /dev/disk4 --set game --backup "$PWD/pc-original.mbr"

# Restore the original sector from a backup file
sudo .venv/bin/xbox-media-drive mode /dev/disk4 --restore "$PWD/xbox-original.mbr"
```

This behavior comes from community research and has **not been tested on real hardware** in this project. See the [Xbox One research wiki on hard drive partitioning](https://xboxoneresearch.github.io/wiki/operating-system/harddrive-partitioning/) and the community converters [XboxOneStorageConverter](https://github.com/BrandonReynolds/XboxOneStorageConverter) and [xboxoneexternal](https://github.com/gitFurious/xboxoneexternal).

## Preservation and recovery

- **No partition changes or file-content writes in the permission workflow.** Its only requested changes are NTFS DACLs. NTFS-3G also maintains its own filesystem metadata when closing a writable volume.
- **Game drive mode keeps its own backup.** Its signature toggle changes only bytes 510:512 and needs the saved original sector for `--restore`; see [Game drive mode](#game-drive-mode-switching-between-xbox-game-storage-and-pc-readable).
- **Offline/external only for the permission workflow.** Mounted volumes and internal physical disks are refused. Select a volume boot sector, not an MBR/GPT whole-disk image; game drive mode is the whole-disk exception above. Attached disk images, NTFS metadata records, Windows' root `System Volume Information` and `$RECYCLE.BIN` folders, and reparse points are excluded/refused as appropriate. Raw NTFS “superfloppy” volumes without a partition table are accepted.
- **Preflight before ACL writes.** All planned descriptors are validated and journaled before changing the first ACL. Existing deny ACEs, complex ACLs, noncanonical ACL order, invalid descriptors and EFS files stop automatic preparation. Reparse points are skipped and reported; their targets are not followed. Hard-linked files are processed once.
- **Durable journal.** Each original and proposed security descriptor is stored in a host-side SQLite journal before changes. Full synchronous commits, and full filesystem sync on macOS, protect the journal. Interrupted operations retain the journal; restore checks actual NTFS descriptors instead of trusting possibly stale progress flags.
- **Restore matches the volume and file identity.** Boot-sector fingerprint and NTFS volume serial prevent using the wrong journal. Files are matched by their MFT record **and sequence number**, so renamed files can be restored and reused/deleted records are not mistaken for the original files. Byte-identical cloned volumes share these identifiers; choose the intended physical drive yourself.
- **Later edits are preserved.** If an object's current descriptor differs from both the recorded original and the prepared descriptor, restore reports a conflict. Missing objects are reported. It restores other matching objects, retains the journal, and returns exit code `3` for follow-up. Retrying restore is safe.
- **For permission changes, the journal is the only way back.** Automatic restoration needs the journal used for preparation, including any appended later. If it is lost, remove the **ALL APPLICATION PACKAGES** and **Authenticated Users** entries added by this tool manually in Windows (Security tab, or `icacls`). Restore multiple journals newest first.
- **Files copied from macOS or Linux need re-preparation.** NTFS-3G does not apply the inherited app grant to files it creates, so files copied after preparation lack it until you Inspect and prepare again with **Add to Existing Journal** (or `prepare --append`). Files created on Windows inherit the grant automatically. This does not change the filesystem type: the drive remains standard NTFS throughout.

A journal reverses this tool's recorded permission changes, not unknown changes made by another utility. If your drive already has Xbox app permissions, inspection reports that; the tool cannot reconstruct permissions from before its first use. It never runs repair, clears hibernation, or enables a force/recovery mount. On request, it can clear only the dirty flag, without repairing anything or resetting the NTFS journal. If NTFS-3G refuses a writable session, the error explains why when it can tell. The usual cause is an NTFS journal left open by an Xbox or Windows PC (common after removing a drive from an Xbox); inspection still works meanwhile, and reports it up front: the app and `inspect` warn when the journal is open (or Windows left its metadata cached), the GUI disables **Prepare for Xbox…** and hides **Clear Dirty Flag…** until it is closed, and the JSON result has `"journal": "clean"`, `"open"` or `"windows-cached"`. The dirty flag isn't set in that case, so a drive can look fine otherwise. Inspect such a drive before mounting it: Linux's ntfs3 refuses a read-write mount of it (for example Mount and Open in Dolphin or KDE's Disks & Devices), and sets the dirty flag itself when you try. To close it, connect the drive to a Windows PC and eject it with Safely Remove Hardware (confirmed on a test drive), or on Linux run `sudo ntfsfix -d` on the NTFS partition, which discards any changes Windows hadn't finished writing. Plain `ntfsfix` also sets the dirty flag.

A journal can also be closed properly and still make Linux's ntfs3 refuse a read-write mount with "failed to replay log file" in `sudo dmesg | grep ntfs3`; this was seen on a drive an Xbox or Windows PC had closed. NTFS-3G and this app consider that journal clean, and `ntfsfix -d` doesn't empty it. Use **Empty Journal…** in the app or `empty-journal` in the CLI (for example `sudo .venv/bin/xbox-media-drive empty-journal /dev/disk4s1`). It is offered only when the journal is closed and not empty (the JSON result's `journal_empty` is `false`), loses no files or data (a closed journal holds no unfinished changes; every change it recorded is already on the drive), and confirms only after reading the whole journal back as empty. Like **Clear Dirty Flag…**, it works only on the volume you inspected and doesn't inspect the drive again. Linux, Windows and the Xbox then start a fresh journal.

Windows sets the dirty flag when it finds a problem, and Explorer then says there's a problem with the drive. Ejecting doesn't clear it; a completed `chkdsk /f` or `ntfsfix -d` does. The app warns about the flag during inspection, preparation and restore, but doesn't refuse permission changes. If a read-only `chkdsk X:` on Windows finds no problems, or on Linux the optional ntfsck check below does, use **Clear Dirty Flag…** in the app or `clear-dirty` in the CLI. The app confirms with a message once it has read the cleared flag back from the drive. It clears the flag only on the volume you inspected (it passes `--expect-volume`, as for `prepare`), so it asks for authorization once and doesn't inspect the drive again. Clearing the flag hides whatever Windows was concerned about; it does not repair anything or reset the journal. Linux's kernel NTFS driver (ntfs3) refuses read-write mounts of dirty drives, and of drives whose journal it can't replay, so a file manager may report "wrong fs type, bad option, bad superblock". `sudo dmesg | grep ntfs3` shows which; `udisksctl mount -b /dev/sdX1 -o ro` mounts the partition read-only meanwhile. Copy off anything you need before letting Windows repair a drive, then inspect it again: on a test drive, a repair moved files into `found.000` and reset their permissions.

On Linux, **Mount Read-Only** works even when ntfs3 refuses a read-write mount because of an open journal, an unreplayable journal, or the dirty flag. It writes nothing to the drive: you can read and copy files off, but can't change them. It needs no password, opens the folder in your file manager, and runs `udisksctl mount -b /dev/sdX1 -o ro` for you. Click **Unmount** before other app actions.

**Optional filesystem check (Linux).** NTFS-3G has no checker, so this app can't tell whether a drive is damaged. If [ntfsck from ntfsprogs-plus](https://github.com/ntfsprogs-plus/ntfsprogs-plus), an open-source NTFS checker, is installed (`sudo apt install ntfsprogs-plus` on Debian and Ubuntu; other distributions package it under the same name), the app can run it for you: **Check Filesystem…** in the desktop app, or `check` in the CLI. The button appears only when ntfsck is found, and `doctor` reports where and whether it is the bundled copy.

- **AppImage.** The [Linux AppImage](#linux-appimage) includes ntfsck 1.0.0 as a fallback, so the check works without installing anything. A system ntfsprogs-plus, if installed, is used first because it gets distribution updates. The bundled copy is used only while the AppImage is mounted from its own `.AppImage` file (not from an extracted copy), and the app then says it ran "the bundled ntfsck".
- **What runs.** Only `ntfsck -n -q` on the unmounted partition or image. `-n` opens the device read-only and answers no to every repair; the app never runs ntfsck in any other mode. It looks for ntfsck only in `/usr/sbin`, `/usr/bin`, `/sbin` and `/bin`, never through `PATH`, and uses it only if root owns it and its directory and others can't write to either. The AppImage's copy must instead be an executable that others can't write, on the AppImage's read-only mount.
- **Results.** Exit code `0` means no problems; `4` means problems that ntfsck left uncorrected (`check` exits `3`). Any other exit code means ntfsck gave no verdict, and the app reports an error with its output. **Clear Dirty Flag…** mentions the latest result for the selected drive.
- **Limits.** ntfsck is young (1.0.0, December 2025), so it can report problems that aren't real. It doesn't replay the NTFS journal, and its documentation recommends repairing journaled volumes in Windows. There are no macOS builds. Windows' `chkdsk` remains authoritative for drives last used by Windows or an Xbox.
- **If it reports problems,** don't clear the dirty flag. Copy off anything you need, run `chkdsk X: /f` on Windows, then inspect the drive again here.

## Building the installers

Both builds must run from a git checkout of this repository (the source archive they produce is made from git's file list) and need internet access. Each downloads its pinned build tools and NTFS-3G into `build/`, checks their SHA-256 digests, and installs nothing system-wide. The app version in the file names comes from `xbox_media_drive/__init__.py`.

### Linux AppImage

On Debian or Ubuntu, install the build tools and the libraries Qt loads while the build renders the icon, then run the script with Python 3.9 or later:

```sh
sudo apt-get install git build-essential pkg-config curl python3-venv autoconf automake libtool libgcrypt20-dev \
  libegl1 libgl1 libopengl0 libxkbcommon0 libfontconfig1 libdbus-1-3
python3 scripts/build-linux.py
```

The result is in `dist/linux/`: `Xbox-Media-Drive-Helper-<version>-<arch>.AppImage`, a source archive and `SHA256SUMS.txt`. To check it, run `QT_QPA_PLATFORM=offscreen ./dist/linux/*.AppImage --self-test` and `./dist/linux/*.AppImage --cli doctor`.

- **Architecture.** The AppImage is for the machine it is built on: `x86_64` or `aarch64`.
- **Which distribution.** The AppImage runs on systems with a glibc at least as new as the build machine's, so build on the oldest distribution you want to support. The published x86-64 builds come from Ubuntu 22.04. An `aarch64` build needs glibc 2.39 or later (Ubuntu 24.04), because PySide6's ARM wheels do.
- **Rebuilding.** `--skip-native-build` reuses the NTFS-3G already built in `build/linux-native`.
- **autoconf, automake, libtool and libgcrypt20-dev** are for the bundled ntfsck, whose source ships without a generated `configure`. libgcrypt only supplies an autoconf macro; ntfsck is built without it.

This package list was checked by building on a clean Ubuntu 24.04 (ARM) system; the x86-64 builds on Ubuntu 22.04 run in this repository's GitHub Actions workflow, whose runner already includes some of these packages.

### macOS app and disk image

On a Mac, install the Xcode Command Line Tools (`xcode-select --install`) and `pkg-config` (`brew install pkgconf`), then:

```sh
python3 scripts/build-macos.py
```

The result is in `dist/macos/`: `Xbox-Media-Drive-Helper-<version>-universal.dmg`, a source archive, `SHA256SUMS.txt`, and the app with its verification report in `universal2/`. The script builds for Apple silicon and Intel together. On an Apple silicon Mac it also runs the Intel half if Rosetta is installed (`softwareupdate --install-rosetta`); without Rosetta that half is built and inspected but not run.

- **Rebuilding.** `--skip-native-build` reuses the NTFS-3G libraries already built; `--skip-dmg` stops after the app bundle.
- **Signing.** Builds are ad-hoc signed unless you pass `--codesign-identity 'Developer ID Application: Your Name (TEAMID)'`.

[macOS packaging and verification](docs/macos-app.md) describes what the script downloads, how it verifies the bundle, and redistribution.

## Tests

```sh
.venv/bin/python -m unittest discover -v
.venv/bin/python scripts/test-native.py .native
```

The ordinary suite covers binary descriptor parsing, ACL preservation/inheritance, deny handling, CLI behavior, GUI gating/layout/authorization quoting, wrong-volume refusal, renamed/reused records, conflicts, failed journal writes, interrupted preparation and repeatable restoration. GUI checks are skipped if PySide6 is not installed.

The native suite builds an **image-only test harness** against NTFS-3G and creates disposable 64 MiB NTFS images, including nested directories, Unicode names, hard links, a Windows system folder and Windows-style auto-inherited descriptors. It exercises the real library's enumeration, security reads/writes and flushes, verifies that read-only inspection changes no image bytes, checks media bytes and the unchanged boot sector, and tests interruption recovery. A test-only context constructor permits owned regular-file images without root; production always uses NTFS-3G's root-checking initializer, which is tested separately. The harness refuses devices and is not loaded by the application. When ntfsck is installed in a system directory, the native suite also checks that it reports a fresh image clean and leaves it byte-for-byte unchanged. The native suite is skipped by ordinary discovery and run explicitly by the second command.

Upstream API: [NTFS-3G security.h](https://github.com/tuxera/ntfs-3g/blob/2026.9.28/include/ntfs-3g/security.h), [security.c](https://github.com/tuxera/ntfs-3g/blob/2026.9.28/libntfs-3g/security.c), [release and checksums](https://github.com/tuxera/ntfs-3g/releases/tag/2026.9.28).

GPL-2.0-or-later. See [LICENSE](LICENSE). Unaffiliated with Microsoft or Xbox.
