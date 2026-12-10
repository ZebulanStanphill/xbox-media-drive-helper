# Xbox One UWP feasibility

Investigated on October 18, 2026, for running the existing prepare/restore tool directly on Xbox One.

## Decision

Do not advertise an Xbox UWP version of the drive preparation/restoration tool. The documented UWP security model does not provide a general way to grant an app access to a drive whose existing permissions already block that app. The Linux/macOS tool remains the supported implementation.

This conclusion concerns normal sandboxed UWP deployment. It is not a claim that all ACL operations are forbidden in every UWP process. No Xbox hardware testing or Windows/UWP compilation was performed during this investigation; later testing of drives prepared on a computer is recorded under [Observed on Xbox](#observed-on-xbox).

## What the documentation establishes

Microsoft documents `SetNamedSecurityInfoW` for both desktop and UWP apps. Its DACL parameter requires the caller to have `WRITE_DAC` or to own the object. API availability alone does not provide those permissions. [SetNamedSecurityInfoW](https://learn.microsoft.com/en-us/windows/win32/api/aclapi/nf-aclapi-setnamedsecurityinfow)

`WRITE_DAC` is the right to modify a DACL. File-content read/write access is a different set of rights; the existing tool's default Modify mask (`0x001301BF`) does not contain `WRITE_DAC` (`0x00040000`). Full control (`0x001F01FF`) does. [Standard access rights](https://learn.microsoft.com/en-us/windows/win32/secauthz/standard-access-rights)

AppContainer processes are limited to the resources granted to their sandbox. Repackaging the host tool as UWP does not give the process additional access to USB storage or the ability to bypass a denied ACL. [AppContainer isolation](https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation)

Microsoft explicitly lists `broadFileSystemAccess` and folder-picker scenarios as unsupported on Xbox. A design that relies on either to select or acquire access to arbitrary USB folders would not have documented Xbox support. [UWP features not supported on Xbox](https://learn.microsoft.com/en-us/uwp/extension-sdks/uwp-limitations-on-xbox)

The `removableStorage` capability enables file access through Windows.Storage, filtered by manifest file-type associations. It is not documented as granting DACL modification rights or bypassing NTFS access checks. [File access permissions](https://learn.microsoft.com/en-us/windows/apps/develop/files/file-access-permissions)

`CreateFile2FromAppW` follows the UWP security model. Substituting a native file-opening API does not by itself establish a supported privileged disk-access path for the existing offline NTFS-3G engine. [CreateFile2FromAppW](https://learn.microsoft.com/en-us/windows/win32/api/fileapifromapp/nf-fileapifromapp-createfile2fromappw)

## Implications for this tool

The permission bootstrap restriction is an inference from those documented requirements: when an Xbox app lacks access to a file and has neither ownership nor a DACL modification grant, it cannot use the ACL API to authorize itself. The app would encounter the same missing permission it was meant to repair. The host implementation solves this by operating offline with root privileges; a UWP wrapper does not supply that equivalent.

An app already granted the necessary rights could potentially edit some accessible ACLs. That conditional case would still need a separate Windows security backend and real Xbox validation. Granting Full control on a computer first would not demonstrate that the app can prepare an initially inaccessible drive on its own.

A console implementation would also need to preserve the existing recovery guarantees. Windows' named security setter can propagate inheritable ACEs to descendants, so a direct call is not a substitute for the current per-object preflight, journal, verification and conflict handling. It must also remain able to verify and resume restoration when removing its own access. Those behaviors have not been implemented or validated on Xbox. [SetNamedSecurityInfoW inheritance behavior](https://learn.microsoft.com/en-us/windows/win32/api/aclapi/nf-aclapi-setnamedsecurityinfow)

## Observed on Xbox

Recorded in December 2026 from testing a Dev Mode UWP port (Dr. Robotnik's Ring Racers) on an Xbox One X in Developer Mode. The app opens its data files directly by path on `E:\` with Win32 and C calls (`GetFileAttributesA`, `CreateFile`, `fopen`).

- **exFAT and FAT32 are refused.** On an exFAT USB drive, and likewise on FAT32, those calls failed with `ERROR_ACCESS_DENIED` (Win32 error 5).
- **NTFS works once both grants are present.** The Xbox refused access until the files' security descriptors granted both **ALL APPLICATION PACKAGES** (`S-1-15-2-1`), for the sandboxed app, and **Authenticated Users** (`S-1-5-11`), for its user account. Drives formatted in Windows already grant Authenticated Users but not ALL APPLICATION PACKAGES; drives formatted on Linux or macOS often lack both.
- **Files copied with NTFS-3G lose the grant.** Copying new files onto a prepared drive from Linux or macOS writes NTFS-3G's default descriptor, without ALL APPLICATION PACKAGES, so the drive must be prepared again (appending to the existing journal).
- **Drive prompt.** For drives of 128 GB or more on USB 3.0, the Xbox asks how to use the drive; **Use for media** keeps it as it is, while **Format storage device** turns it into encrypted game storage. Only the first media USB drive was mounted as `E:`.

The explanation that fits these results and the documentation above: an AppContainer process may open a file by path only where the file's DACL allows both the app's package identity and its user, and exFAT and FAT32 store no DACLs, so there is nothing that could allow it. It is a restriction on sandboxed apps; unsandboxed desktop programs read those filesystems normally. Other Dev Mode apps that use direct paths on `E:\` are expected to behave the same way, but only the one app above was tested.

The brokered route through `KnownFolders.RemovableDevices` (the `removableStorage` capability above) is reported to reach exFAT and FAT32 drives, though it was not tested here. It returns only the file types declared in the app manifest's file-type associations and gives no ordinary paths for C or C++ file I/O, so a port that loads arbitrary data files, add-ons or mods cannot use it instead.

## What a companion could do

A separately scoped UWP companion could test reading explicitly accessible media, and test creating/reading/deleting its own temporary file where permitted. It would need to distinguish its own sandbox's access from another app's access. A successful test on one folder would not prove drive-wide access, NTFS format, DACL modification rights, or successful preparation/restoration.

No such companion is included in this release. It would not replace the requested preparation/restoration functionality.
