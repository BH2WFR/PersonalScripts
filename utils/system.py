"""Operating-system integration, privilege, and permission helpers."""

import base64
import ctypes
import importlib
import json
import os
import platform
import plistlib
import shutil
import signal
import socket
import subprocess
import sys
import time
import threading
from collections.abc import Callable, Sequence
from enum import StrEnum
from dataclasses import dataclass, field
from typing import cast

from .ansi import *


# gsudo can wrap Windows PowerShell in cmd.exe (8191 characters including its options).
_GSUDO_POWERSHELL_LIMIT = 8000


class LinuxGui(StrEnum):
    """Linux display environments recognized by the launcher."""

    NO_GUI = "no-gui"
    X11 = "x11"
    WAYLAND = "wayland"


_DISK_QUERY_TIMEOUT = 60
_DISK_LINUX_COLUMNS = "NAME,PATH,TYPE,SIZE,FSTYPE,LABEL,UUID,PARTUUID,MOUNTPOINTS,MODEL,SERIAL,TRAN,RM,RO,PTTYPE,FSAVAIL"


@dataclass
class DiskInfo:
    """One disk, partition, filesystem, or virtual block device.

    Attributes:
        device: OS device path or name (not a persistent identity).
        kind: Native device type, such as disk, part, lvm, or APFS container.
        size: Capacity in bytes, or None when unavailable; zero is valid.
        free: Filesystem free/available bytes, or None; not disk unallocated space.
        label: Filesystem label, if reported.
        filesystem: Native filesystem type, if known.
        mounts: Drive roots and directory mount points; excludes volume GUIDs.
        identifiers: Named identifiers, keeping disk, partition, and volume IDs distinct.
        details: Platform-specific descriptive fields, including topology references.
        children: Dependent devices. Shared devices may appear under multiple parents.
        shared_capacity: APFS parent container capacity in bytes, when confirmed.
    """

    device: str
    kind: str
    size: int | None = None
    free: int | None = None
    label: str = ""
    filesystem: str = ""
    mounts: list[str] = field(default_factory=list)
    identifiers: dict[str, str] = field(default_factory=dict)
    details: dict[str, str] = field(default_factory=dict)
    children: list["DiskInfo"] = field(default_factory=list)
    shared_capacity: int | None = None


@dataclass
class DiskScan:
    """Read-only inventory with explicit partial-result diagnostics.

    Attributes:
        devices: Root devices, including virtual devices exposed by the OS.
        warnings: Failed optional queries or incomplete topology explanations.
    """

    devices: list[DiskInfo] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _disk_record(value: object) -> dict[str, object]:
    """Validate a native JSON/plist mapping at the parser boundary."""
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ValueError("Expected a device information object")
    return cast(dict[str, object], value)


def _disk_records(value: object) -> list[dict[str, object]]:
    """Accept native empty arrays, singleton objects, or arrays of objects."""
    if value is None:
        return []
    if isinstance(value, dict):
        return [_disk_record(value)]
    if not isinstance(value, list):
        raise ValueError("Expected a device information array")
    return [_disk_record(item) for item in cast(list[object], value)]


def _disk_text(value: object) -> str:
    """Normalize optional native scalar text without turning null into an ID."""
    return str(value).strip() if value is not None else ""


def _disk_size(value: object) -> int | None:
    """Read nonnegative native byte counts, preserving unknown and zero."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (str, int)):
        try:
            number = int(value)
            return number if number >= 0 else None
        except ValueError:
            pass
    return None


def _disk_strings(value: object) -> list[str]:
    """Normalize singleton/array text fields and remove absent entries."""
    values = cast(list[object], value) if isinstance(value, list) else [value]
    return list(dict.fromkeys(text for item in values if (text := _disk_text(item))))


def _disk_fields(data: dict[str, object], mapping: dict[str, str]) -> dict[str, str]:
    """Pick named scalar fields without inventing missing values."""
    return {label: value for key, label in mapping.items() if (value := _disk_text(data.get(key)))}


def _disk_run(command: list[str]) -> bytes:
    """Run a bounded read-only query; failures include the native diagnostic."""
    environment = os.environ.copy()
    environment["LC_ALL"] = "C"
    try:
        result = subprocess.run(command, capture_output=True, timeout=_DISK_QUERY_TIMEOUT, env=environment)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"Cannot query {command[0]}: {exc}") from exc
    if result.returncode:
        error = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"{command[0]} failed ({result.returncode}): {error}")
    return result.stdout


def _disk_linux_node(data: dict[str, object]) -> DiskInfo:
    """Preserve lsblk dependency trees, including unmounted and stacked devices."""
    node = DiskInfo(
        device=_disk_text(data.get("path")) or f"/dev/{_disk_text(data.get('name'))}",
        kind=_disk_text(data.get("type")), size=_disk_size(data.get("size")),
        free=_disk_size(data.get("fsavail")), label=_disk_text(data.get("label")),
        filesystem=_disk_text(data.get("fstype")),
        mounts=_disk_strings(data.get("mountpoints", data.get("mountpoint"))),
        identifiers=_disk_fields(data, {"serial": "Hardware serial", "uuid": "Filesystem UUID", "partuuid": "Partition UUID"}),
        details=_disk_fields(data, {"model": "Model", "tran": "Transport", "pttype": "Partition table"}),
        children=[_disk_linux_node(child) for child in _disk_records(data.get("children"))],
    )
    for key, label in (("rm", "Removable media"), ("ro", "Read-only")):
        if data.get(key) is not None:
            node.details[label] = "yes" if data[key] in (True, 1, "1") else "no"
    return node


def _disk_scan_linux() -> DiskScan:
    """Query lsblk, with the older single-mountpoint column as a fallback."""
    command = ["lsblk", "--json", "--bytes", "--tree", "--output", _DISK_LINUX_COLUMNS]
    warnings: list[str] = []
    try:
        raw = _disk_run(command)
    except RuntimeError as exc:
        if "unknown column" not in str(exc).lower() or "MOUNTPOINTS" not in str(exc):
            raise
        command[-1] = _DISK_LINUX_COLUMNS.replace("MOUNTPOINTS", "MOUNTPOINT")
        raw = _disk_run(command)
        warnings.append("This lsblk version exposes only one mount point per filesystem.")
    data = _disk_record(json.loads(raw))
    if "blockdevices" not in data:
        raise ValueError("lsblk response has no blockdevices array")
    return DiskScan([_disk_linux_node(node) for node in _disk_records(data["blockdevices"])], warnings)


# Emit explicit properties rather than serializing provider-dependent CIM objects.
# GUID access paths are identities, not evidence of a drive/directory mount.
_DISK_WINDOWS_QUERY = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$notes = [Collections.Generic.List[string]]::new()
$disks = @(Get-Disk | Sort-Object Number)
$parts = @()
$volumes = @()
$cimVolumes = @()
$physical = @()
try { $parts = @(Get-Partition) } catch { $notes.Add("Partition query failed: $_") }
try { $volumes = @(Get-Volume) } catch { $notes.Add("Volume query failed: $_") }
try { $cimVolumes = @(Get-CimInstance Win32_Volume) } catch { $notes.Add("Volume serial query failed: $_") }
try { $physical = @(Get-CimInstance Win32_DiskDrive) } catch { $notes.Add("Physical disk query failed: $_") }
$seen = @{}
function Read-Volume($v, $accessPaths) {
    $id = [string]$v.Path
    $seen[$id] = $true
    $cv = $cimVolumes | Where-Object { $_.DeviceID -eq $id } | Select-Object -First 1
    $ids = @{ 'Volume GUID path' = $id }
    if ($null -ne $cv -and $null -ne $cv.SerialNumber) {
        $hex = ([uint32]$cv.SerialNumber).ToString('X8')
        $ids['Volume serial'] = $hex.Insert(4, '-')
    }
    $mounts = @($accessPaths | Where-Object { $_ -and $_ -notlike '\\?\Volume{*' })
    if ([int][char]$v.DriveLetter -gt 0) { $mounts += "$($v.DriveLetter):\" }
    @{
        device = $id; kind = 'volume'; size = $v.Size; free = $v.SizeRemaining
        label = [string]$v.FileSystemLabel; filesystem = [string]$v.FileSystemType
        mounts = @($mounts | Select-Object -Unique); identifiers = $ids
        details = @{ 'Health' = [string]$v.HealthStatus; 'Drive type' = [string]$v.DriveType }
    }
}
$nodes = @(
    foreach ($d in $disks) {
        $hw = $physical | Where-Object { $_.Index -eq $d.Number } | Select-Object -First 1
        $children = @(
            foreach ($p in @($parts | Where-Object { $_.DiskNumber -eq $d.Number } | Sort-Object PartitionNumber)) {
                $letter = [string]$p.DriveLetter
                $vs = @($volumes | Where-Object {
                    ($_.Path -and $_.Path -in $p.AccessPaths) -or
                    ([int][char]$p.DriveLetter -gt 0 -and [string]$_.DriveLetter -eq $letter)
                })
                $pids = @{}
                if ($p.Guid) { $pids['Partition GUID'] = [string]$p.Guid }
                @{
                    device = "Disk $($d.Number) / Partition $($p.PartitionNumber)"
                    kind = 'partition'; size = $p.Size; identifiers = $pids
                    mounts = @($p.AccessPaths | Where-Object { $_ -and $_ -notlike '\\?\Volume{*' })
                    details = @{ 'Partition type' = [string]$p.Type; 'Offset (bytes)' = [string]$p.Offset }
                    children = @(foreach ($v in $vs) { Read-Volume $v $p.AccessPaths })
                }
            }
        )
        $ids = @{ 'Hardware serial' = [string]$d.SerialNumber; 'Disk unique ID' = [string]$d.UniqueId }
        if ($d.Guid -and $d.Guid -ne [guid]::Empty) { $ids['Disk GUID'] = [string]$d.Guid }
        if ([string]$d.PartitionStyle -eq 'MBR') { $ids['MBR signature'] = ([uint32]$d.Signature).ToString('X8') }
        @{
            device = "\\.\PHYSICALDRIVE$($d.Number)"; kind = 'disk'; size = $d.Size
            identifiers = $ids; children = $children
            details = @{
                'Model' = [string]$d.FriendlyName; 'Transport' = [string]$d.BusType
                'Partition table' = [string]$d.PartitionStyle; 'Read-only' = [string]$d.IsReadOnly
                'Offline' = [string]$d.IsOffline; 'Health' = [string]$d.HealthStatus
                'Media type' = [string]$hw.MediaType
            }
        }
    }
    foreach ($hw in $physical) {
        if ($hw.Index -notin $disks.Number) {
            $notes.Add("$($hw.DeviceID): Storage topology unavailable (for example, a dynamic disk).")
            @{
                device = [string]$hw.DeviceID; kind = 'disk'; size = $hw.Size
                identifiers = @{ 'Hardware serial' = [string]$hw.SerialNumber }
                details = @{ 'Model' = [string]$hw.Model; 'Transport' = [string]$hw.InterfaceType }
            }
        }
    }
    foreach ($v in $volumes) {
        if (-not $seen.ContainsKey([string]$v.Path)) {
            $node = Read-Volume $v @()
            $node.details['Topology'] = 'No partition association reported'
            $node
        }
    }
)
@{ devices = $nodes; warnings = @($notes) } | ConvertTo-Json -Depth 12 -Compress
"""


def _disk_windows_node(data: dict[str, object]) -> DiskInfo:
    """Read the explicit Windows helper contract and omit empty optional IDs."""
    return DiskInfo(
        device=_disk_text(data.get("device")), kind=_disk_text(data.get("kind")),
        size=_disk_size(data.get("size")), free=_disk_size(data.get("free")),
        label=_disk_text(data.get("label")), filesystem=_disk_text(data.get("filesystem")),
        mounts=_disk_strings(data.get("mounts")),
        identifiers={k: v for k, raw in sorted(_disk_record(data.get("identifiers", {})).items()) if (v := _disk_text(raw))},
        details={k: v for k, raw in sorted(_disk_record(data.get("details", {})).items()) if (v := _disk_text(raw))},
        children=[_disk_windows_node(child) for child in _disk_records(data.get("children"))],
    )


def _disk_scan_windows() -> DiskScan:
    """Collect Windows Storage topology and supplemental CIM identity fields."""
    executable = shutil.which("pwsh")
    if not executable:
        raise RuntimeError("PowerShell 7 (pwsh) is required for Windows disk discovery.")
    raw = _disk_run([executable, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _DISK_WINDOWS_QUERY])
    data = _disk_record(json.loads(raw.decode("utf-8-sig")))
    if "devices" not in data:
        raise ValueError("PowerShell response has no devices array")
    return DiskScan([_disk_windows_node(node) for node in _disk_records(data["devices"])], _disk_strings(data.get("warnings")))


def _disk_scan_macos() -> DiskScan:
    """Read diskutil topology, enriching every device with its info property list."""
    listing = _disk_record(plistlib.loads(_disk_run(["diskutil", "list", "-plist"])))
    if "AllDisksAndPartitions" not in listing:
        raise ValueError("diskutil response has no AllDisksAndPartitions array")
    result = DiskScan()
    nodes: dict[str, DiskInfo] = {}

    def read_node(entry: dict[str, object], kind: str) -> DiskInfo:
        """Keep list metadata when a device disappears during its info query."""
        identifier = _disk_text(entry.get("DeviceIdentifier"))
        if not identifier:
            raise ValueError("diskutil returned a device without an identifier")
        data = dict(entry)
        try:
            data.update(_disk_record(plistlib.loads(_disk_run(["diskutil", "info", "-plist", identifier]))))
        except (RuntimeError, ValueError, plistlib.InvalidFileException) as exc:
            result.warnings.append(f"{identifier}: details unavailable: {exc}")
        if kind == "disk" and _disk_text(data.get("APFSContainerReference")) == identifier:
            kind = "APFS container"
        identifiers = _disk_fields(data, {"VolumeUUID": "Volume UUID"})
        native_uuid = _disk_text(data.get("DiskUUID"))
        if native_uuid:
            if kind == "partition":
                identifiers["Partition UUID"] = native_uuid
            elif kind == "APFS container":
                identifiers["APFS container UUID"] = native_uuid
            elif native_uuid.casefold() != identifiers.get("Volume UUID", "").casefold():
                # Preserve an otherwise unclassified native ID without calling
                # it a physical partition or assuming it is a volume UUID.
                identifiers["Disk UUID (diskutil)"] = native_uuid
        node = DiskInfo(
            device=_disk_text(data.get("DeviceNode")) or f"/dev/{identifier}", kind=kind,
            size=_disk_size(data.get("TotalSize", data.get("Size"))),
            free=_disk_size(data.get("VolumeFreeSpace")), label=_disk_text(data.get("VolumeName")),
            filesystem=_disk_text(data.get("FilesystemType")), mounts=_disk_strings(data.get("MountPoint")),
            identifiers=identifiers,
            details=_disk_fields(data, {
                "MediaName": "Media name", "BusProtocol": "Transport", "Content": "Content",
                "Internal": "Internal", "RemovableMedia": "Removable media", "VirtualOrPhysical": "Device class",
                "ReadOnlyMedia": "Read-only media", "ReadOnlyVolume": "Read-only volume",
                "Mounted": "Mounted", "APFSContainerReference": "APFS container",
            }),
        )
        nodes[identifier] = node
        for key, child_kind in (("Partitions", "partition"), ("APFSVolumes", "APFS volume")):
            node.children.extend(read_node(child, child_kind) for child in _disk_records(entry.get(key)))
        return node

    result.devices = [read_node(entry, "disk") for entry in _disk_records(listing["AllDisksAndPartitions"])]
    # APFS storage is shared. Keep synthesized containers separate, with explicit
    # physical-store references instead of falsely assigning a single parent.
    if any("apfs" in f"{node.filesystem} {node.details}".lower() for node in nodes.values()):
        try:
            apfs = _disk_record(plistlib.loads(_disk_run(["diskutil", "apfs", "list", "-plist"])))
            for container in _disk_records(apfs.get("Containers")):
                reference = _disk_text(container.get("ContainerReference"))
                node = nodes.get(reference)
                if node is None:
                    node = read_node({"DeviceIdentifier": reference}, "APFS container")
                    result.devices.append(node)
                node.kind = "APFS container"
                container_uuid = _disk_text(container.get("APFSContainerUUID"))
                native_uuid = node.identifiers.get("Disk UUID (diskutil)", "")
                if native_uuid and native_uuid.casefold() == container_uuid.casefold():
                    del node.identifiers["Disk UUID (diskutil)"]
                node.identifiers.update(_disk_fields(container, {"APFSContainerUUID": "APFS container UUID"}))
                ceiling = _disk_size(container.get("CapacityCeiling"))
                if ceiling is not None:
                    node.size = ceiling
                stores = [_disk_text(store.get("DeviceIdentifier")) for store in _disk_records(container.get("PhysicalStores"))]
                node.details["Physical stores"] = ", ".join(stores)
                node.details["Capacity"] = "Shared by APFS volumes; do not sum child capacities"
                for volume in _disk_records(container.get("Volumes")):
                    identifier = _disk_text(volume.get("DeviceIdentifier"))
                    child = nodes.get(identifier)
                    if child is None:
                        child = read_node(volume, "APFS volume")
                        node.children.append(child)
                    child.identifiers.update(_disk_fields(volume, {"APFSVolumeUUID": "Volume UUID"}))
                    native_uuid = child.identifiers.get("Disk UUID (diskutil)", "")
                    if native_uuid and native_uuid.casefold() == child.identifiers.get("Volume UUID", "").casefold():
                        del child.identifiers["Disk UUID (diskutil)"]
                for child in node.children:
                    if child.kind == "APFS volume":
                        child.shared_capacity = node.size
        except (RuntimeError, ValueError, plistlib.InvalidFileException) as exc:
            result.warnings.append(f"APFS topology unavailable: {exc}")
    return result



class System:
    @staticmethod
    def scan_disks() -> DiskScan:
        """Discover connected disks, partitions, volumes, and native identifiers.

        Returns:
            Inventory including unmounted devices and warnings for partial queries.
            Unknown values remain absent. Virtual devices are retained as reported
            by the OS; shared devices can appear in multiple dependency branches.

        Raises:
            RuntimeError: Unsupported platform, missing tool, timeout, or failed scan.
            ValueError: Native output is malformed or lacks its inventory field.

        Side effects:
            Runs read-only OS commands, without elevation, mounting, or printing.
            Each subprocess has a 60-second timeout. Hardware may change during a scan.
        """
        try:
            if sys.platform == "win32":
                return _disk_scan_windows()
            if sys.platform == "linux":
                return _disk_scan_linux()
            if sys.platform == "darwin":
                return _disk_scan_macos()
        except plistlib.InvalidFileException as exc:
            raise ValueError(f"Invalid diskutil property list: {exc}") from exc
        raise RuntimeError(f"Unsupported disk inventory platform: {sys.platform}")



    @staticmethod
    def get_arch() -> str:
        """Return the normalized machine architecture."""
        machine = platform.machine().lower()
        if machine in ("x86_64", "amd64"):
            return "amd64"
        if machine in ("x86", "i386", "i686"):
            return "386"
        if machine in ("arm64", "aarch64"):
            return "arm64"
        if machine.startswith("arm"):
            return "arm"
        return machine

    @staticmethod
    def get_computer_name() -> str:
        """Return the computer hostname."""
        return socket.gethostname()

    @staticmethod
    def get_os_name() -> str:
        """Return a human-readable operating-system name and version."""
        if sys.platform == "darwin":
            version = platform.mac_ver()[0]
            return f"macOS {version}" if version else "macOS"
        if sys.platform == "linux":
            return f"Linux ({platform.release()})"
        if sys.platform == "win32":
            edition = platform.win32_edition()
            base = f"Windows {platform.release()} {platform.version()}"
            return f"{base} {edition}" if edition else base
        return sys.platform

    @staticmethod
    def get_linux_gui() -> LinuxGui | None:
        """Return the Linux display environment inferred from process variables.

        Returns:
            The detected Wayland, X11, or headless environment on Linux;
            ``None`` on other operating systems. Wayland takes precedence when
            both display variables are present.
        """
        if sys.platform != "linux":
            return None
        if os.environ.get("WAYLAND_DISPLAY"):
            return LinuxGui.WAYLAND
        if os.environ.get("DISPLAY"):
            return LinuxGui.X11
        return LinuxGui.NO_GUI

    @staticmethod
    def is_headless() -> bool:
        """Return True if the environment likely has no GUI/display available."""
        if sys.platform == "darwin":
            return False
        if sys.platform == "linux":
            return System.get_linux_gui() is LinuxGui.NO_GUI
        if sys.platform != "win32":
            return not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY")
        return False

    @staticmethod
    def open_browser_safe(url: str) -> None:
        """Open *url* in the default browser, silently skip on headless systems."""
        if System.is_headless():
            return
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception:
            pass

    @staticmethod
    def enable_dpi_awareness() -> None:
        """Enable per-monitor DPI awareness on Windows (no-op on other platforms)."""
        if sys.platform != "win32":
            return

        user32 = ctypes.windll.user32
        # Windows 10+ recommended: Per Monitor V2
        try:
            DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)
            if user32.SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2):
                return
        except Exception:
            pass

        # Win8.1 fallback
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
            return
        except Exception:
            pass

        # Older systems fallback
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass

    @staticmethod
    def is_elevated() -> bool:
        """Check if the current process has administrator/root privileges.

        Returns True on Windows (admin) or macOS/Linux (root). Detection
        failures are treated as non-elevated.
        """
        if sys.platform == "win32":
            try:
                return ctypes.windll.shell32.IsUserAnAdmin() != 0
            except Exception:
                return False
        else:
            try:
                return os.geteuid() == 0
            except AttributeError:
                return False

    @staticmethod
    def _restart_command(entry: str | None = None, args: Sequence[str] | None = None) -> list[str]:
        """Return the command that re-launches the current program."""
        executable = os.path.abspath(sys.executable)
        args = sys.argv[1:] if args is None else args
        if getattr(sys, "frozen", False) or "__compiled__" in globals():
            return [executable, *args]
        return [executable, os.path.abspath(entry or sys.argv[0]), *args]

    @staticmethod
    def _elevation_command(
        helper_name: str,
        helper_executable: str,
        restart_command: list[str],
    ) -> list[str]:
        """Wrap a restart command for the selected elevation helper."""
        if sys.platform == "win32":
            flags = ["--direct", "--wait"] if helper_name == "gsudo" else ["--inline"]
            return [helper_executable, *flags, *System._windows_restart_powershell(restart_command)]
        command = [helper_executable, "-u", "root"]
        if sys.platform == "linux":
            desktop_vars = ("DISPLAY", "WAYLAND_DISPLAY", "XDG_DATA_HOME", "XDG_DATA_DIRS")
            preserved = ",".join(name for name in desktop_vars if name in os.environ)
            if preserved:
                command.append(f"--preserve-env={preserved}")
        return [*command, *restart_command]

    @staticmethod
    def _windows_restart_powershell(restart_command: list[str], *, console_pid: int | None = None) -> list[str]:
        """Build a PowerShell invocation that preserves the target's Windows argv.

        gsudo can collapse consecutive spaces after an embedded double quote.
        Quote the target arguments with list2cmdline, then carry the executable
        path and command line together as Base64-encoded UTF-8 JSON. Only the
        Base64 text enters PowerShell source. ProcessStartInfo passes the
        decoded command line directly to the child.
        """
        command_data = {
            "program": restart_command[0],
            "argument_line": subprocess.list2cmdline(restart_command[1:]),
        }
        command_json = json.dumps(command_data, ensure_ascii=False, separators=(",", ":"))
        payload = base64.b64encode(command_json.encode("utf-8")).decode("ascii")
        attach = ""
        if console_pid is not None:
            # runas grants a new token. Attach the hidden helper before starting
            # the target so it inherits the original console and its input buffer.
            attach = (
                "Add-Type -Namespace PersonalScripts -Name NativeConsole -MemberDefinition '"
                '[System.Runtime.InteropServices.DllImport("kernel32.dll")] public static extern bool FreeConsole(); '
                '[System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError=true)] '
                "public static extern bool AttachConsole(uint pid); "
                "public static void WaitThroughInterrupts() { System.Console.CancelKeyPress += (s,e) => e.Cancel = true; }'; "
                "[void][PersonalScripts.NativeConsole]::FreeConsole(); "
                f"if (![PersonalScripts.NativeConsole]::AttachConsole({console_pid})) {{ throw "
                "(New-Object ComponentModel.Win32Exception) }; "
                "[PersonalScripts.NativeConsole]::WaitThroughInterrupts(); "
            )
        bootstrap = (
            f"$ErrorActionPreference = 'Stop'; {attach}"
            f"$json = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{payload}')); "
            "$command = ConvertFrom-Json -InputObject $json; "
            "$startInfo = [Diagnostics.ProcessStartInfo]::new($command.program, $command.argument_line); "
            "$startInfo.UseShellExecute = $false; "
            "$process = [Diagnostics.Process]::Start($startInfo); "
            "$process.WaitForExit(); "
            "exit $process.ExitCode"
        )
        return [
            os.path.expandvars(r"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"),
            "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", bootstrap,
        ]

    @staticmethod
    def _windows_helper_available(name: str, executable: str) -> bool:
        """Probe supported gsudo syntax and inbox sudo settings without elevation."""
        if name == "gsudo":
            result = subprocess.run(
                [executable, "--help"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                check=False, timeout=10,
            )
            if result.returncode or b"--direct" not in result.stdout:
                return False
            settings = subprocess.run(
                [executable, "config"], capture_output=True, check=False, timeout=10,
            )
            lines = settings.stdout.lower().splitlines()
            return settings.returncode == 0 and all(
                any(line.startswith(key + b' = "false"') for line in lines)
                for key in (b"newwindow.force", b"securityenforceuacisolation")
            )
        # Only inbox sudo has a documented interactive --inline mode.
        inbox_sudo = os.path.expandvars(r"%SystemRoot%\System32\sudo.exe")
        if os.path.normcase(executable) != os.path.normcase(inbox_sudo):
            return False
        import winreg

        access = winreg.KEY_READ | winreg.KEY_WOW64_64KEY
        for key, optional in ((r"SOFTWARE\Microsoft\Windows\CurrentVersion\Sudo", False),
                              (r"SOFTWARE\Policies\Microsoft\Windows\Sudo", True)):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0, access) as settings:
                    mode, _ = winreg.QueryValueEx(settings, "Enabled")
            except FileNotFoundError:
                if optional:
                    continue
                return False
            if not isinstance(mode, int) or mode < 3:  # 3 permits inline I/O.
                return False
        return True

    @staticmethod
    def _windows_native_restart(restart_command: list[str]) -> int:
        """Attach a UAC-approved process to the original console and return its status."""
        from ._windows_elevation import has_console, is_gui_executable, run_as_admin

        if has_console():
            command = System._windows_restart_powershell(restart_command, console_pid=os.getpid())
            return run_as_admin(command, hidden=True)
        if is_gui_executable(restart_command[0]):
            return run_as_admin(restart_command, hidden=False)
        raise OSError("No original Windows console is available for interactive elevation")

    @staticmethod
    def _restart_windows(restart_command: list[str]) -> None:
        """Try interactive helpers in order, stopping once a process has started."""
        failures: list[str] = []
        for name in ("gsudo", "sudo"):
            executable = shutil.which(name)
            if executable is None:
                failures.append(f"{name}: not found in PATH")
                continue
            try:
                if not System._windows_helper_available(name, executable):
                    failures.append(f"{name} is disabled or unsupported")
                    continue
                command = System._elevation_command(name, executable, restart_command)
                if name == "gsudo" and len(subprocess.list2cmdline(command)) > _GSUDO_POWERSHELL_LIMIT:
                    failures.append("gsudo: command too long for its PowerShell wrapper")
                    continue
                result = subprocess.run(command, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                failures.append(f"{name}: failed to start ({exc})")
                continue
            if result.returncode:
                print(f"{FLRed}{name} exited with status {result.returncode}.{CRst}", file=sys.stderr)
            raise SystemExit(result.returncode)

        try:
            code = System._windows_native_restart(restart_command)
        except OSError as exc:
            failures.append(f"Windows UAC: {exc}")
        else:
            if code:
                print(f"{FLRed}Windows UAC helper or elevated tool exited with status {code}.{CRst}", file=sys.stderr)
            raise SystemExit(code)

        print(f"{FLRed}Elevation failed: {'; '.join(failures)}.{CRst}", file=sys.stderr)
        print(
            f"{FLYellow}Run this script from an Administrator PowerShell "
            f"window, or install gsudo with Scoop and retry.{CRst}\n"
            f"  {FGray}scoop install gsudo{CRst}", file=sys.stderr,
        )
        sys.exit(1)

    @staticmethod
    def restart_elevated(*, entry: str | None = None, args: Sequence[str] | None = None) -> None:
        """Re-execute the current script with administrator/root privileges.

        Call once after help, argument validation and platform checks, before
        operational output or work. Returns only when already elevated.
        Linux and macOS replace the process using sudo. Windows tries interactive
        gsudo, inline Windows sudo and finally native UAC in the original console.
        A started tool's exit status is final.

        Args:
            entry: Script path for a programmatic entry point. Defaults to sys.argv[0].
            args: Arguments excluding the script name. Defaults to sys.argv[1:].

        Raises:
            SystemExit: The elevated process finished or elevation failed.
        """
        if System.is_elevated():
            return

        restart_command = System._restart_command(entry, args)

        if sys.platform == "win32":
            # The elevated foreground tool owns Ctrl+C while its parent waits.
            previous = None
            if threading.current_thread() is threading.main_thread():
                previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
            try:
                System._restart_windows(restart_command)
            finally:
                if previous is not None:
                    signal.signal(signal.SIGINT, previous)
            return

        sudo = shutil.which("sudo")
        if sudo is None:
            print(f"{FLRed}Cannot elevate: sudo not found in PATH.{CRst}", file=sys.stderr)
            raise SystemExit(1)
        try:
            os.execv(
                sudo,
                System._elevation_command("sudo", sudo, restart_command),
            )
        except OSError as exc:
            print(f"{FLRed}Cannot start sudo: {exc}{CRst}", file=sys.stderr)
            raise SystemExit(1) from exc

    @staticmethod
    def try_restart_elevated() -> bool:
        """Compatibility entry for mandatory elevation. Failures raise SystemExit."""
        System.restart_elevated()
        return True

    @staticmethod
    def open_with_default_app(path: str) -> None:
        """Open a file or directory with the OS default application."""
        abs_path = os.path.abspath(path)
        if sys.platform == "win32":
            os.startfile(abs_path)
        elif sys.platform == "darwin":
            subprocess.run(["open", abs_path], check=False)
        else:
            subprocess.run(["xdg-open", abs_path], check=False)

    @staticmethod
    def can_reveal_file() -> bool:
        """Check whether the desktop can select a file in its file manager."""
        if sys.platform == "win32":
            return True
        if sys.platform == "darwin":
            return os.path.isfile("/usr/bin/open")
        command = shutil.which("dbus-send")
        if not command:
            return False
        for method in ("ListActivatableNames", "ListNames"):
            try:
                reply = subprocess.run(
                    [command, "--session", "--print-reply", "--reply-timeout=500",
                     "--dest=org.freedesktop.DBus", "/org/freedesktop/DBus", f"org.freedesktop.DBus.{method}"],
                    capture_output=True, check=True, timeout=1,
                )
            except (OSError, subprocess.SubprocessError):
                return False
            if b'"org.freedesktop.FileManager1"' in reply.stdout:
                return True
        return False

    @staticmethod
    def reveal_file(path: str | os.PathLike[str], *, require_selection: bool = False) -> None:
        """Show a file in Explorer or Finder, or open its parent on other desktops.

        On Windows, call from a COM-initialized thread, such as the Qt GUI thread.
        On Linux, require_selection requests FileManager1.ShowItems via the session
        bus and propagates an error if selection is unavailable.
        """
        filename = os.path.abspath(path)
        if sys.platform == "win32":
            # OleDLL checks each HRESULT, including failure to parse a network path.
            shell = ctypes.OleDLL("shell32")
            item = ctypes.c_void_p()
            shell.SHParseDisplayName(ctypes.c_wchar_p(filename), None, ctypes.byref(item), 0, None)
            try:
                shell.SHOpenFolderAndSelectItems(item, 0, None, 0)
            finally:
                ctypes.windll.ole32.CoTaskMemFree(item)
        elif sys.platform == "darwin":
            subprocess.run(["/usr/bin/open", "-R", filename], check=True, timeout=5)
        elif require_selection:
            from pathlib import Path
            subprocess.run([
                "dbus-send", "--session", "--print-reply", "--reply-timeout=4000",
                "--dest=org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                "org.freedesktop.FileManager1.ShowItems", f"array:string:{Path(filename).as_uri()}", "string:",
            ], check=True, capture_output=True, timeout=5)
        else:
            System.open_with_default_app(os.path.dirname(filename))

    @staticmethod
    def notify(title: str, body: str) -> None:
        """Send a desktop notification (best-effort, silently fails)."""
        try:
            if sys.platform == "win32":
                try:
                    from win10toast import ToastNotifier
                    ToastNotifier().show_toast(title, body, duration=5, threaded=True)
                except ImportError:
                    pass
            elif sys.platform == "darwin":
                subprocess.run([
                    "osascript", "-e",
                    f'display notification "{body}" with title "{title}"',
                ], check=False, capture_output=True)
            else:
                subprocess.run(["notify-send", title, body], check=False, capture_output=True)
        except Exception:
            pass

    @staticmethod
    def check_macos_accessibility_permission(*, prompt: bool = False) -> bool:
        """Return whether this process has macOS Accessibility access.

        When prompt is true, macOS may show its native authorization prompt.
        Non-macOS platforms return True.
        """
        if sys.platform != "darwin":
            return True
        try:
            # These symbols are injected dynamically by PyObjC and are absent
            # from its static type stubs, so resolve them at runtime.
            application_services = importlib.import_module("ApplicationServices")
            is_trusted_with_options = getattr(
                application_services,
                "AXIsProcessTrustedWithOptions",
            )
            prompt_option = getattr(
                application_services,
                "kAXTrustedCheckOptionPrompt",
            )
            return bool(is_trusted_with_options({
                prompt_option: prompt,
            }))
        except (ImportError, AttributeError, OSError):
            try:
                framework = ctypes.CDLL(
                    "/System/Library/Frameworks/"
                    "ApplicationServices.framework/ApplicationServices"
                )
                framework.AXIsProcessTrusted.argtypes = []
                framework.AXIsProcessTrusted.restype = ctypes.c_bool
                return bool(framework.AXIsProcessTrusted())
            except (AttributeError, OSError):
                return False

    @staticmethod
    def check_macos_screen_recording_permission(
        *,
        request: bool = False,
    ) -> bool:
        """Return whether this process has macOS Screen Recording access.

        When request is true, macOS may show its native authorization prompt.
        Non-macOS platforms return True.
        """
        if sys.platform != "darwin":
            return True
        try:
            framework = ctypes.CDLL(
                "/System/Library/Frameworks/"
                "CoreGraphics.framework/CoreGraphics"
            )
            function_name = (
                "CGRequestScreenCaptureAccess"
                if request
                else "CGPreflightScreenCaptureAccess"
            )
            check = getattr(framework, function_name)
            check.argtypes = []
            check.restype = ctypes.c_bool
            return bool(check())
        except (AttributeError, OSError):
            return False

    @staticmethod
    def ensure_macos_permissions(
        *,
        accessibility: bool = False,
        screen_recording: bool = False,
        timeout_s: float = 60.0,
        prompt: bool = True,
    ) -> bool:
        """Ensure requested macOS TCC permissions are available.

        System prompts and settings panes still require explicit user approval.
        This method waits up to timeout_s for that approval. Non-macOS
        platforms return True.
        """
        if sys.platform != "darwin":
            return True

        accessibility_ok = (
            not accessibility
            or System.check_macos_accessibility_permission(prompt=prompt)
        )
        screen_recording_ok = (
            not screen_recording
            or System.check_macos_screen_recording_permission(request=prompt)
        )
        if accessibility_ok and screen_recording_ok:
            return True

        missing: list[str] = []
        if not accessibility_ok:
            missing.append("Accessibility (mouse/keyboard control)")
        if not screen_recording_ok:
            missing.append("Screen Recording (screenshot capture)")

        print(f"{FLYellow}============================================{CRst}")
        print(f"{FLYellow}Missing required permissions:{CRst}")
        for item in missing:
            print(f"{FLYellow}   - {item}{CRst}")
        print(f"{FLYellow}Grant them to this terminal or Python executable in:{CRst}")
        print(f"{FLCyan}System Settings -> Privacy & Security{CRst}")
        print(f"{FLYellow}Then return here; permission status will be rechecked.{CRst}")
        print(f"{FLYellow}============================================{CRst}")

        subprocess.run(
            ["open", "x-apple.systempreferences:com.apple.preference.security"],
            check=False,
            capture_output=True,
        )

        print(f"{FLCyan}Waiting for permissions... (timeout: {timeout_s}s){CRst}")
        deadline = time.monotonic() + max(0.0, timeout_s)
        while time.monotonic() < deadline:
            accessibility_ok = (
                not accessibility
                or System.check_macos_accessibility_permission()
            )
            screen_recording_ok = (
                not screen_recording
                or System.check_macos_screen_recording_permission()
            )
            if accessibility_ok and screen_recording_ok:
                print(f"{FLGreen}All permissions granted.{CRst}")
                return True
            time.sleep(1.0)

        print(f"{FLRed}Permissions not granted within timeout.{CRst}")
        return False

    @staticmethod
    def wait_for_macos_screen_capture_approval(
        capture_probe: Callable[[], object],
    ) -> bool:
        """Trigger and wait for macOS direct-screen-capture approval.

        On recent macOS versions, the first direct CoreGraphics capture can
        display a second confirmation dialog even when Screen Recording is
        already granted. There is no reliable public preflight result for that
        dialog, so the user explicitly confirms that it has been handled. The
        probe is run again before this method returns successfully.

        The caller supplies a small, non-persistent capture operation so this
        utility does not depend on a particular screenshot library.
        """
        if sys.platform != "darwin":
            return True

        print(f"{FLCyan}Checking direct screen-capture authorization...{CRst}")
        try:
            capture_probe()
        except Exception as exc:
            print(f"{FLRed}Initial screen-capture probe failed: {exc}{CRst}")
            return False

        print()
        print(f"{FLYellow}If macOS displayed a screen-capture dialog, handle it now.{CRst}")
        print(f"{FLYellow}Click Allow, or grant access in System Settings.{CRst}")
        try:
            input(
                f"{FLCyan}After the dialog is closed and access is granted, "
                f"press Enter to continue...{CRst}"
            )
        except (EOFError, OSError):
            print(f"{FLRed}Cannot wait for permission confirmation on this input.{CRst}")
            return False

        if not System.check_macos_screen_recording_permission():
            print(f"{FLRed}Screen Recording permission is still unavailable.{CRst}")
            return False

        try:
            capture_probe()
        except Exception as exc:
            print(f"{FLRed}Screen-capture verification failed: {exc}{CRst}")
            return False

        print(f"{FLGreen}Screen-capture authorization confirmed.{CRst}")
        return True
