"""Platform discovery and conservative checks before offline access."""
import errno
import hashlib
import json
import os
import plistlib
import re
import shutil
import stat
import struct
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from . import DriveError

MAC_DISK_ACCESS = ("macOS blocked access to {}. Open System Settings → Privacy & Security → Full Disk Access, "
                   "turn on Xbox Media Drive Helper (add it with + if it isn't listed), then quit and reopen the app "
                   "and try again.")


def mac_full_disk_access():
    if sys.platform != "darwin":
        return None
    try:
        # The system TCC database tests Full Disk Access without prompting for consent.
        with open("/Library/Application Support/com.apple.TCC/TCC.db", "rb"):
            return True
    except OSError as exc:
        return False if exc.errno == errno.EPERM else None


def system_environment(environ=None):
    """The environment for system programs such as lsblk, udisksctl and pkexec.

    A frozen Linux build points LD_LIBRARY_PATH at its bundled libraries, which are older than a current
    distribution's (the AppImage is built on Ubuntu 22.04). System programs must load their own, so restore
    the caller's original value, which PyInstaller keeps in LD_LIBRARY_PATH_ORIG.
    """
    env = dict(os.environ if environ is None else environ)
    if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if original:
            env["LD_LIBRARY_PATH"] = original
        else:
            env.pop("LD_LIBRARY_PATH", None)
    return env


# Names the listing tools give FAT-family filesystems: lsblk says exfat and vfat, diskutil says exfat and msdos.
NOT_NTFS = {"exfat": "exFAT", "vfat": "FAT32", "msdos": "FAT32", "fat32": "FAT32", "fat16": "FAT", "fat12": "FAT"}


def not_ntfs_message(name):
    """Why an exFAT or FAT volume can't be prepared, and what to do instead."""
    return ("This volume is {0}, not NTFS. Xbox apps that open files by path, as Dev Mode ports and emulators "
            "commonly do, need NTFS: the Xbox lets such an app open a file only where the drive's permissions allow "
            "both the app and its user account, and {0} has no file permissions, so the Xbox denies access and there "
            "is nothing for this tool to grant. Copy your files off, reformat the volume as NTFS, copy them back, "
            "then prepare it here.".format(name))


def not_ntfs_note(filesystem):
    """The message for a listed filesystem type, or None when it may be NTFS."""
    name = NOT_NTFS.get(str(filesystem or "").lower())
    return not_ntfs_message(name) if name else None


def eject_warning():
    """Which Eject to avoid: the file manager's, not anything in this app."""
    if sys.platform == "darwin":
        return "Don't use Eject in Finder: it disconnects the drive."
    return "Don't use Eject or Safely Remove in your file manager: they disconnect the drive."


def run(args):
    try:
        result = subprocess.run(args, capture_output=True, check=True, timeout=30, env=system_environment())
        return result.stdout
    except (OSError, subprocess.SubprocessError) as exc:
        # CalledProcessError's text omits the tool's own explanation, e.g. diskutil's "dissented by PID".
        detail = ""
        if isinstance(exc, subprocess.CalledProcessError):
            detail = "\n".join(text.decode(errors="replace").strip() for text in (exc.stderr, exc.stdout)
                               if text and text.strip())
        raise DriveError("Could not run {}: {}".format(args[0], detail or exc)) from exc


@dataclass
class Device:
    path: str
    label: str
    size: int
    filesystem: str
    mounted: bool
    external: bool
    disk: str = ""

    def to_dict(self):
        return asdict(self)


def linux_nodes():
    data = json.loads(run(["lsblk", "--json", "--bytes", "--paths", "--output",
                           "NAME,PATH,TYPE,FSTYPE,LABEL,SIZE,MOUNTPOINTS,RM,TRAN,HOTPLUG,PKNAME"]))
    found = []

    def visit(node, external=False, parent=None):
        external = external or bool(node.get("rm")) or bool(node.get("hotplug")) or node.get("tran") == "usb"
        if parent and not node.get("pkname"):
            node["pkname"] = parent
        found.append((node, external))
        for child in node.get("children", []):
            visit(child, external, node["path"])

    for node in data.get("blockdevices", []):
        visit(node)
    return found


def mac_info(path):
    return plistlib.loads(run(["diskutil", "info", "-plist", path]))


def discover():
    if sys.platform == "darwin":
        data = plistlib.loads(run(["diskutil", "list", "-plist", "external", "physical"]))
        devices = []
        for disk in data.get("AllDisksAndPartitions", []):
            for node in disk.get("Partitions") or [disk]:
                path = "/dev/" + node["DeviceIdentifier"]
                info = mac_info(path)
                devices.append(Device(path, info.get("VolumeName") or info.get("MediaName") or "Unnamed volume",
                                      info.get("TotalSize", info.get("Size", 0)),
                                      info.get("FilesystemType") or info.get("Content") or node.get("Content") or "unknown",
                                      bool(info.get("MountPoint")), True,
                                      "/dev/" + info.get("ParentWholeDisk", disk["DeviceIdentifier"])))
        return devices
    if sys.platform.startswith("linux"):
        nodes = linux_nodes()
        return [Device(node["path"], node.get("label") or node["path"], int(node.get("size") or 0),
                       node.get("fstype") or "unknown", any(node.get("mountpoints") or []), external,
                       _linux_whole_disk(node, nodes)["path"])
                for node, external in nodes if external and node["type"] in ("part", "disk")
                and (node["type"] == "part" or not node.get("children"))]
    raise DriveError("Supported platforms are Linux and macOS.")


def resolve_path(path):
    try:
        return str(Path(path).expanduser().resolve(strict=True))
    except FileNotFoundError:
        if not str(path).startswith("/dev/"):
            raise DriveError("{} was not found.".format(path)) from None
        raise DriveError("{} is no longer connected. If you ejected it in your file manager, unplug and reconnect "
                         "the drive and click Refresh drives. Next time, click Unmount in this app instead."
                         .format(path)) from None


def mac_device(target):
    """Return the buffered block device path and its info for an external physical macOS device."""
    if not re.fullmatch(r"/dev/r?disk\d+(s\d+)?", target):
        raise DriveError("Unsupported macOS device path.")
    # Use buffered block devices: these permit the small reads used by this tool.
    target = target.replace("/dev/rdisk", "/dev/disk", 1)
    info = mac_info(target)
    if info.get("Internal", True) or info.get("VirtualOrPhysical") == "Virtual":
        raise DriveError("Only external physical drives can be modified.")
    return target, info


def require_mac_partition(info):
    if info.get("WholeDisk") and info.get("Content") in ("GUID_partition_scheme", "FDisk_partition_scheme"):
        raise DriveError("Select the NTFS partition (for example /dev/disk4s1), not the whole disk.")


def linux_device(target):
    """Return the lsblk node of an external Linux device."""
    match = next(((node, external) for node, external in linux_nodes()
                  if os.path.realpath(node["path"]) == target), None)
    if not match or not match[1]:
        raise DriveError("Only external drives reported by lsblk can be modified.")
    return match[0]


def _linux_whole_disk(node, nodes):
    """Follow lsblk parent links, including stacked block devices."""
    seen = set()
    while node.get("pkname"):
        parent = node["pkname"]
        parent = parent if parent.startswith("/") else "/dev/" + parent
        if parent in seen:
            raise DriveError("Could not resolve the whole external disk.")
        seen.add(parent)
        match = next((candidate for candidate, _ in nodes
                      if os.path.realpath(candidate["path"]) == os.path.realpath(parent)), None)
        if match is None:
            raise DriveError("Could not resolve the whole external disk.")
        node = match
    if node.get("type") != "disk":
        raise DriveError("Select a whole external physical disk.")
    return node


def whole_disk(path):
    """Resolve a selected device to its canonical whole-disk path."""
    target = resolve_path(path)
    mode = os.stat(target).st_mode
    if stat.S_ISREG(mode):
        raise DriveError("Game-drive mode applies to a whole external disk, not an image.")
    if not (stat.S_ISBLK(mode) or stat.S_ISCHR(mode)):
        raise DriveError("Select a whole external physical disk.")
    if sys.platform == "darwin":
        if not re.fullmatch(r"/dev/r?disk\d+(s\d+)?", target):
            raise DriveError("Unsupported macOS device path.")
        target = target.replace("/dev/rdisk", "/dev/disk", 1)
        info = mac_info(target)
        parent = info.get("ParentWholeDisk")
        if parent:
            target = "/dev/" + parent
            if not re.fullmatch(r"/dev/disk\d+", target):
                raise DriveError("Unsupported macOS device path.")
            info = mac_info(target)
        if not info.get("WholeDisk"):
            raise DriveError("Select a whole external physical disk.")
        return target
    if sys.platform.startswith("linux"):
        nodes = linux_nodes()
        node = next((node for node, _ in nodes if os.path.realpath(node["path"]) == target), None)
        if node is None:
            raise DriveError("The selected disk is no longer connected.")
        return os.path.realpath(_linux_whole_disk(node, nodes)["path"])
    raise DriveError("Supported platforms are Linux and macOS.")


def _linux_descendants(node):
    yield node
    for child in node.get("children", []):
        yield from _linux_descendants(child)


def _linux_disk_nodes(target):
    nodes = linux_nodes()
    disk = next((node for node, _ in nodes if os.path.realpath(node["path"]) == target), None)
    if disk is None:
        raise DriveError("The selected disk is no longer connected.")
    # Include both the nested lsblk tree and nodes linked through PKNAME.
    found = {node["path"]: node for node in _linux_descendants(disk)}
    for node, _ in nodes:
        try:
            if os.path.realpath(_linux_whole_disk(node, nodes)["path"]) == target:
                found[node["path"]] = node
        except DriveError:
            continue
    return list(found.values())


def is_disk_mounted(path):
    """Whether any volume on the selected whole disk is mounted."""
    target = whole_disk(path)
    if sys.platform == "darwin":
        listing = plistlib.loads(run(["diskutil", "list", "-plist", target]))
        identifiers = listing.get("AllDisks", [])
        for disk in listing.get("AllDisksAndPartitions", []):
            identifiers += [node["DeviceIdentifier"] for node in disk.get("Partitions", [])]
        return any(bool(mac_info("/dev/" + name).get("MountPoint"))
                   for name in set(identifiers + [target.removeprefix("/dev/")]))
    nodes = _linux_disk_nodes(target)
    if any(any(node.get("mountpoints") or []) for node in nodes):
        return True
    keys = set()
    for node in nodes:
        device_id = os.stat(node["path"]).st_rdev
        keys.add("{}:{}".format(os.major(device_id), os.minor(device_id)))
    return any(line.split()[2] in keys for line in Path("/proc/self/mountinfo").read_text().splitlines())


def validate_whole_disk(path):
    """Require an unmounted external physical disk for game-drive mode."""
    target = whole_disk(path)
    if sys.platform == "darwin":
        mac_device(target)
    elif sys.platform.startswith("linux"):
        linux_device(target)
    if is_disk_mounted(target):
        raise DriveError("The disk or one of its volumes is mounted. Click Unmount in this app first.")
    return target


def validate_target(path):
    """Return a canonical, unmounted image or external partition path."""
    target = resolve_path(path)
    mode = os.stat(target).st_mode
    if stat.S_ISREG(mode):
        if os.stat(target).st_nlink != 1:
            raise DriveError("Use an NTFS image with exactly one host filesystem link.")
        if sys.platform == "darwin":
            images = plistlib.loads(run(["hdiutil", "info", "-plist"]))
            if any(os.path.realpath(image.get("image-path", "")) == target for image in images.get("images", [])):
                raise DriveError("Detach this image with hdiutil before accessing it offline.")
        elif sys.platform.startswith("linux"):
            for backing in Path("/sys/block").glob("loop*/loop/backing_file"):
                name = backing.read_text().strip()
                if name and os.path.exists(name) and os.path.samefile(name, target):
                    raise DriveError("Detach this image from its loop device before accessing it offline.")
        return target
    if not (stat.S_ISBLK(mode) or stat.S_ISCHR(mode)):
        raise DriveError("Select an external NTFS partition or an NTFS volume image.")
    if sys.platform == "darwin":
        target, info = mac_device(target)
        if info.get("MountPoint"):
            raise DriveError("Unmount the selected volume first: click Unmount in this app, or run diskutil unmount {}. "
                             "{}".format(target, eject_warning()))
        require_mac_partition(info)
    elif sys.platform.startswith("linux"):
        node = linux_device(target)
        if any(node.get("mountpoints") or []) or node.get("children"):
            raise DriveError("Unmount the selected volume (click Unmount in this app, or run udisksctl unmount -b {}) "
                             "and select its NTFS partition, not the whole disk.".format(target))
        # Kernel mount info includes bind mounts, aliases and other mount namespaces visible here.
        device_id = os.stat(target).st_rdev
        key = "{}:{}".format(os.major(device_id), os.minor(device_id))
        if any(line.split()[2] == key for line in Path("/proc/self/mountinfo").read_text().splitlines()):
            raise DriveError("The selected device is mounted. Click Unmount in this app, "
                             "or run udisksctl unmount -b {}.".format(target))
    else:
        raise DriveError("Supported platforms are Linux and macOS.")
    return target


def is_mounted(path):
    """Whether path is a mounted device. Images and missing paths are not; validate_target reports those."""
    try:
        target = str(Path(path).expanduser().resolve(strict=True))
        mode = os.stat(target).st_mode
    except OSError:
        return False
    if not (stat.S_ISBLK(mode) or stat.S_ISCHR(mode)):
        return False
    if sys.platform == "darwin":
        if not re.fullmatch(r"/dev/r?disk\d+(s\d+)?", target):
            return False
        info = mac_info(target.replace("/dev/rdisk", "/dev/disk", 1))
        return bool(info.get("MountPoint"))
    if sys.platform.startswith("linux"):
        return any(any(node.get("mountpoints") or []) for node, _ in linux_nodes()
                   if os.path.realpath(node["path"]) == target)
    return False


def unmount(path, whole=False):
    """Unmount a mounted external partition without ejecting or disconnecting it. Needs no privileges."""
    target = whole_disk(path) if whole else resolve_path(path)
    mode = os.stat(target).st_mode
    if not (stat.S_ISBLK(mode) or stat.S_ISCHR(mode)):
        raise DriveError("Only external partitions can be unmounted.")
    if sys.platform == "darwin":
        target, info = mac_device(target)
        if not whole:
            require_mac_partition(info)
        command = ["diskutil", "unmountDisk" if whole else "unmount", target]
    elif sys.platform.startswith("linux"):
        node = linux_device(target)
        if not whole and node.get("children"):
            raise DriveError("Select the NTFS partition, not the whole disk.")
        if not shutil.which("udisksctl"):
            raise DriveError("udisksctl is not installed. Unmount {0} with your file manager or sudo umount {0}.".format(target))
        command = ["udisksctl", "unmount", "-b", target]
    else:
        raise DriveError("Supported platforms are Linux and macOS.")
    try:
        if whole and sys.platform.startswith("linux"):
            for node in reversed(_linux_disk_nodes(target)):
                if any(node.get("mountpoints") or []):
                    run(["udisksctl", "unmount", "-b", node["path"]])
        else:
            run(command)
    except DriveError as exc:
        raise DriveError("{}\nClose any apps or windows using the drive, then try again.".format(exc)) from exc
    return target


def mount_read_only(path):
    """Mount an external Linux partition without writing to it."""
    if not sys.platform.startswith("linux"):
        raise DriveError("Mounting from this app is available on Linux only.")
    target = resolve_path(path)
    if not stat.S_ISBLK(os.stat(target).st_mode):
        raise DriveError("Only external partitions can be mounted.")
    node = linux_device(target)
    if node.get("children"):
        raise DriveError("Select the NTFS partition, not the whole disk.")
    mountpoints = [point for point in node.get("mountpoints", []) if point]
    if mountpoints:
        raise DriveError("{} is already mounted at {}. Click Unmount first to remount it read-only.".format(
            target, mountpoints[0]))
    if not shutil.which("udisksctl"):
        raise DriveError("udisksctl is not installed. Mount manually with sudo mount -o ro {} /mnt".format(target))
    try:
        output = run(["udisksctl", "mount", "-b", target, "-o", "ro"])
    except DriveError as exc:
        raise DriveError("{}\nCheck sudo dmesg | grep ntfs3 | tail -5".format(exc)) from exc
    mountpoint = next((point for fresh, _ in linux_nodes()
                       if os.path.realpath(fresh["path"]) == target
                       for point in fresh.get("mountpoints", []) if point), None)
    if not mountpoint:
        if isinstance(output, bytes):
            output = output.decode(errors="replace")
        prefix = "Mounted {} at ".format(target)
        for line in output.splitlines():
            if line.startswith(prefix):
                mountpoint = line[len(prefix):].removesuffix(".")
                break
    if not mountpoint:
        raise DriveError("{} was mounted but its mount point could not be found. Unmount it before continuing.".format(target))
    if not os.statvfs(mountpoint).f_flag & os.ST_RDONLY:
        raise DriveError("The volume was mounted at {} but NOT read-only. Unmount it before continuing.".format(mountpoint))
    return {"device": target, "mountpoint": mountpoint}


def identity(path):
    try:
        with open(path, "rb", buffering=0) as disk:
            boot = disk.read(512)
    except PermissionError as exc:
        # Privacy protection (TCC) denies raw removable-disk access with EPERM, even to root.
        if sys.platform == "darwin" and exc.errno == errno.EPERM:
            raise DriveError(MAC_DISK_ACCESS.format(path)) from exc
        raise
    if boot[3:11] == b"EXFAT   ":
        raise DriveError(not_ntfs_message("exFAT") + " No changes made.")
    # FAT32 names itself at offset 82 of its boot sector; FAT12 and FAT16 do at offset 54.
    if boot[3:11] != b"NTFS    " and (boot[82:90] == b"FAT32   " or boot[54:59] in (b"FAT12", b"FAT16")):
        raise DriveError(not_ntfs_message("FAT32" if boot[82:90] == b"FAT32   " else "FAT") + " No changes made.")
    if len(boot) != 512 or boot[3:11] != b"NTFS    " or boot[510:512] != b"\x55\xaa":
        raise DriveError("This is not an NTFS volume boot sector. Select a partition, not an MBR/GPT disk. No changes made.")
    sector_size = struct.unpack_from("<H", boot, 11)[0]
    sectors = struct.unpack_from("<Q", boot, 40)[0]
    if sector_size not in (512, 1024, 2048, 4096) or not sectors or not boot[13]:
        raise DriveError("Invalid NTFS geometry.")
    return {"serial": boot[72:80].hex(), "boot_sha256": hashlib.sha256(boot).hexdigest(),
            "volume_bytes": sectors * sector_size}


def require_host_backup(backup, target):
    path = Path(backup).expanduser().absolute()
    if not path.parent.is_dir() or path.is_symlink():
        raise DriveError("Choose a journal in an existing folder on your computer.")
    if str(path.resolve()) == target or (path.exists() and os.path.samefile(path, target)):
        raise DriveError("The recovery journal must be separate from the NTFS volume.")
    # A selected unmounted block device cannot contain an accessible host path.
    return str(path)
