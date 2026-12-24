"""Windows security operations for file-permission-repair.py.

Read and write a single opened object. Never propagate a new grant through
inheritance or identify the recipient by the elevated process's account name.
"""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Buffer, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

if sys.platform != "win32":
    raise ImportError("File permission repair requires Windows.")

import ntsecuritycon as rights
import pywintypes
import win32api
import win32con
import win32file
import win32security as security
from winerror import ERROR_INSUFFICIENT_BUFFER

if TYPE_CHECKING:
    from _win32typing import PyACL, PyHANDLE, PySECURITY_DESCRIPTOR, PySID  # pyright: ignore[reportMissingModuleSource]


MODIFY = rights.FILE_GENERIC_READ | rights.FILE_GENERIC_WRITE | rights.FILE_GENERIC_EXECUTE | rights.DELETE
_INFO = security.OWNER_SECURITY_INFORMATION | security.GROUP_SECURITY_INFORMATION | security.DACL_SECURITY_INFORMATION
_SHARE = win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE
_OPEN_FLAGS = win32con.FILE_FLAG_BACKUP_SEMANTICS | win32file.FILE_FLAG_OPEN_REPARSE_POINT
_DENY_GROUPS = rights.SE_GROUP_ENABLED | rights.SE_GROUP_USE_FOR_DENY_ONLY
_GENERIC_MAPPING = (ctypes.c_ulong * 4)(
    rights.FILE_GENERIC_READ, rights.FILE_GENERIC_WRITE, rights.FILE_GENERIC_EXECUTE, rights.FILE_ALL_ACCESS,
)
_access_check = ctypes.WinDLL("advapi32", use_last_error=True).AccessCheck
_access_check.argtypes = (
    ctypes.c_char_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_int),
)
_access_check.restype = ctypes.c_int

type FileId = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class Recipient:
    """Bind the displayed name to a SID and an identification token, absent for Everyone."""

    name: str
    sid: PySID
    token: PyHANDLE | None
    deny_sids: tuple[PySID, ...] = ()


def current_user(caller_pid: int | None) -> Recipient:
    """Identify the waiting caller, or use the linked user token on direct elevated launches."""
    if caller_pid is not None:
        process = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, caller_pid)
        token = security.OpenProcessToken(process, win32con.TOKEN_QUERY | win32con.TOKEN_DUPLICATE)
    else:
        token = security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY | win32con.TOKEN_DUPLICATE)
        if security.GetTokenInformation(token, security.TokenElevationType) == security.TokenElevationTypeFull:
            token = security.GetTokenInformation(token, security.TokenLinkedToken)
    if security.GetTokenInformation(token, security.TokenElevation):
        raise PermissionError("No non-elevated token is available. Start from a standard console.")
    sid = security.GetTokenInformation(token, security.TokenUser)[0]
    try:
        user, domain, _ = security.LookupAccountSid(None, sid)
        name = f"{domain}\\{user}" if domain else user
    except pywintypes.error:
        name = security.ConvertSidToStringSid(sid)
    # pywin32 returns a managed PyHANDLE despite the int annotation in its stubs.
    check_token = security.DuplicateToken(token, security.SecurityIdentification)
    groups = security.GetTokenInformation(token, security.TokenGroups)
    deny_sids = (sid, *(group for group, flags in groups if flags & _DENY_GROUPS))
    return Recipient(name, sid, cast("PyHANDLE", check_token), deny_sids)


def everyone() -> Recipient:
    """Use the well-known World SID regardless of Windows display language."""
    return Recipient("Everyone", security.CreateWellKnownSid(security.WinWorldSid), None)


def _user_access(descriptor: PySECURITY_DESCRIPTOR, token: PyHANDLE) -> int:
    """Ask Windows to evaluate enabled groups, deny-only groups and ACE ordering."""
    granted = ctypes.c_ulong()
    status = ctypes.c_int()
    size = ctypes.c_ulong(256)
    while True:
        privileges = ctypes.create_string_buffer(size.value)
        if _access_check(
            bytes(cast(Buffer, descriptor)), int(token), rights.MAXIMUM_ALLOWED, _GENERIC_MAPPING, privileges,
            ctypes.byref(size), ctypes.byref(granted), ctypes.byref(status),
        ):
            return granted.value if status.value else 0
        error = ctypes.get_last_error()
        if error != ERROR_INSUFFICIENT_BUFFER or size.value <= len(privileges):
            raise ctypes.WinError(error)


def _missing(descriptor: PySECURITY_DESCRIPTOR, recipient: Recipient) -> int:
    """Return only the Modify bits still needed for this particular object."""
    if recipient.token is not None:
        return MODIFY & ~_user_access(descriptor, recipient.token)

    # Everyone is a group, not a token. Count only applicable World grants,
    # never rights that the caller has through other accounts or groups.
    acl = descriptor.GetSecurityDescriptorDacl()
    if acl is None:
        return 0
    missing = MODIFY
    for index in range(acl.GetAceCount()):
        (kind, flags), mask, sid = acl.GetAce(index)
        if flags & security.INHERIT_ONLY_ACE or sid != recipient.sid:
            continue
        if kind == security.ACCESS_DENIED_ACE_TYPE and mask & missing:
            raise PermissionError("An existing rule denies Modify rights to Everyone.")
        if kind == security.ACCESS_ALLOWED_ACE_TYPE:
            missing &= ~mask
    return missing


def _check_grant(acl: PyACL, recipient: Recipient, missing: int) -> None:
    """Reject changes that could reorder rules or override an inherited denial."""
    inherited = explicit_allow = False
    for index in range(acl.GetAceCount()):
        (kind, flags), mask, sid = acl.GetAce(index)
        if kind not in (security.ACCESS_ALLOWED_ACE_TYPE, security.ACCESS_DENIED_ACE_TYPE):
            raise PermissionError("Unsupported access rule. No change made.")
        deny = kind == security.ACCESS_DENIED_ACE_TYPE
        if flags & security.INHERITED_ACE:
            inherited = True
            # An explicit allow precedes even an inherited deny. For Everyone
            # the new grant could affect any denied user or group.
            if deny and not flags & security.INHERIT_ONLY_ACE and mask & missing:
                if recipient.token is None or sid in recipient.deny_sids:
                    raise PermissionError("The grant would override an inherited deny rule.")
        elif inherited or (deny and explicit_allow):
            raise PermissionError("The existing ACL is not in canonical order. No change made.")
        elif not deny:
            explicit_allow = True


def _proposed_acl(descriptor: PySECURITY_DESCRIPTOR, recipient: Recipient) -> PyACL | None:
    """Check a proposed object-only allow rule in memory before changing the file."""
    missing = _missing(descriptor, recipient)
    if not missing:
        return None
    acl = descriptor.GetSecurityDescriptorDacl()
    if acl is None:
        raise PermissionError("Could not evaluate the unrestricted security descriptor.")
    _check_grant(acl, recipient, missing)
    acl.AddAccessAllowedAceEx(acl.GetAclRevision(), 0, missing, recipient.sid)
    descriptor.SetSecurityDescriptorDacl(True, acl, False)
    if _missing(descriptor, recipient):
        raise PermissionError("An existing restriction prevents granting Modify. No change made.")
    return acl


class SkippedLink(Exception):
    """The file is a reparse point or has other hard-linked names."""


@contextmanager
def _open_target(path: str, *, write: bool) -> Iterator[tuple[int, FileId]]:
    # MAXIMUM_ALLOWED prevents SetSecurityInfo from propagating existing
    # inheritable rules to children outside the requested scope.
    access = rights.MAXIMUM_ALLOWED if write else win32con.READ_CONTROL | rights.FILE_READ_ATTRIBUTES
    with closing(win32file.CreateFile(path, access, _SHARE, None, win32con.OPEN_EXISTING, _OPEN_FLAGS, None)) as file:
        handle = int(file)
        attributes, _, _, _, volume, _, _, links, high, low = win32file.GetFileInformationByHandle(handle)
        if attributes & win32con.FILE_ATTRIBUTE_REPARSE_POINT:
            raise SkippedLink("reparse point")
        if links > 1 and not attributes & win32con.FILE_ATTRIBUTE_DIRECTORY:
            raise SkippedLink("multiple hard links share this ACL")
        yield handle, (volume, high, low)


def inspect_target(path: str, recipient: Recipient) -> FileId | None:
    """Return the identity to recheck after confirmation, or None if already accessible."""
    with _open_target(path, write=False) as (handle, identity):
        descriptor = security.GetSecurityInfo(handle, security.SE_FILE_OBJECT, _INFO)
        return identity if _proposed_acl(descriptor, recipient) is not None else None


def repair(path: str, identity: FileId, recipient: Recipient) -> bool:
    """Recheck the identity and current ACL, apply any missing grant and verify it."""
    with _open_target(path, write=True) as (handle, actual):
        if actual != identity:
            raise OSError("The target changed after the scan. No change made.")
        descriptor = security.GetSecurityInfo(handle, security.SE_FILE_OBJECT, _INFO)
        acl = _proposed_acl(descriptor, recipient)
        if acl is None:
            return False
        # pywin32 accepts None for unused owner, group and SACL parameters.
        security.SetSecurityInfo(
            handle, security.SE_FILE_OBJECT, security.DACL_SECURITY_INFORMATION,
            None, None, acl, None,  # pyright: ignore[reportArgumentType]
        )
        updated = security.GetSecurityInfo(handle, security.SE_FILE_OBJECT, _INFO)
        if _missing(updated, recipient):
            raise PermissionError("Modify permission could not be verified after the update.")
        return True
