"""Optional one-way playlist sync into rekordbox through the rbsync CLI.

rbsync (https://github.com/YasiSaps/rekordbox-playlist-sync) updates an
existing rekordbox playlist in place from an .m3u8 file while preserving
playlist IDs, cues and beatgrids. It writes rekordbox's database, so this
module only runs it when the user explicitly enables the option, backs off if
rekordbox is open, and refuses destructive removals unless opted in.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional


def find_rbsync(command: str = "") -> str:
    """Locate the rbsync executable from a configured command or common paths."""
    requested = str(command or "").strip()
    if requested:
        expanded = str(Path(requested).expanduser())
        if any(separator in requested for separator in (os.sep, "/", "\\")):
            return expanded if Path(expanded).is_file() else ""
        located = shutil.which(expanded)
        if located:
            return located
    located = shutil.which("rbsync")
    if located:
        return located
    candidates = [
        Path.home() / ".local" / "bin" / "rbsync",
        Path.home() / ".rbsync" / "bin" / "rbsync",
    ]
    if os.name == "nt":
        local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        candidates.insert(0, local / "rbsync" / "bin" / "rbsync.exe")
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return ""


def _result(status: str, message: str, **extra: Any) -> Dict[str, Any]:
    result = {
        "status": status,
        "message": message,
        "added": int(extra.pop("added", 0) or 0),
        "removed": int(extra.pop("removed", 0) or 0),
        "unchanged": int(extra.pop("unchanged", 0) or 0),
        "not_in_collection": list(extra.pop("not_in_collection", []) or []),
        "missing_files": list(extra.pop("missing_files", []) or []),
    }
    result.update(extra)
    return result


def _command_for(
    executable: str,
    action: str,
    playlist_name: str,
    playlist_file: Path,
    *,
    create: bool,
    allow_untested: bool,
    strict: bool,
    json_output: bool,
    db_path: str,
) -> List[str]:
    command = [executable, action]
    if json_output:
        command.append("--json")
    command.extend(["--playlist", playlist_name])
    if create:
        command.append("--create")
    if strict:
        command.append("--strict")
    if allow_untested:
        command.append("--allow-untested")
    if db_path:
        command.extend(["--db", str(Path(db_path).expanduser())])
    command.append(str(playlist_file))
    return command


def _parse_plan_output(stdout: str, stderr: str) -> Optional[Dict[str, Any]]:
    text = str(stdout or "").strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
    except ValueError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            parsed = json.loads(text[start:end + 1])
        except ValueError:
            return None
    return parsed if isinstance(parsed, dict) else None


def _last_line(text: str) -> str:
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    for line in lines:
        if line.lower().startswith(("error", "blocked", "done", "warning")):
            return line[:400]
    return (lines[-1] if lines else "")[:400]


def _relocation_only(remove: List[Any], playlist_file: Path) -> bool:
    """Allow removals only when they replace old missing locations with the same filename."""
    try:
        text = playlist_file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return False
    desired_names = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "://" in line:
            continue
        candidate = Path(line).expanduser()
        if not candidate.is_absolute():
            candidate = playlist_file.parent / candidate
        desired_names.add(candidate.name.casefold())
    if not desired_names:
        return False
    for item in remove:
        if not isinstance(item, dict):
            return False
        raw_path = str(item.get("path") or "").strip()
        if not raw_path or Path(raw_path).is_file():
            return False
        if Path(raw_path).name.casefold() not in desired_names:
            return False
    return True


def sync_playlist_to_rekordbox(
    playlist_name: str,
    playlist_file: str | Path,
    *,
    command: str = "",
    allow_untested: bool = False,
    create: bool = True,
    allow_removals: bool = False,
    db_path: str = "",
    timeout: int = 90,
) -> Dict[str, Any]:
    """Plan and (when safe) apply a playlist update with rbsync.

    Never raises for the normal operating conditions: missing rbsync,
    rekordbox running, new tracks not yet in the collection, or destructive
    removals are all returned as a structured status for the UI/task state.
    """
    name = str(playlist_name or "").strip()
    path = Path(str(playlist_file or "")).expanduser()
    if not name:
        return _result("failed", "The watched playlist needs a name for Rekordbox sync.")
    if not path.is_file():
        return _result("failed", "The cumulative playlist file does not exist yet.")
    executable = find_rbsync(command)
    if not executable:
        return _result(
            "unavailable",
            "rbsync is not installed or not on PATH. Install it, then enter its path in Settings → Connections.",
        )

    plan_command = _command_for(
        executable, "plan", name, path,
        create=create, allow_untested=False, strict=False, json_output=True, db_path=db_path,
    )
    try:
        planned = subprocess.run(
            plan_command, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, check=False,
        )
    except FileNotFoundError:
        return _result("unavailable", "rbsync could not be started. Check its path in Settings → Connections.")
    except subprocess.TimeoutExpired:
        return _result("failed", "rbsync plan timed out.")
    except OSError as error:
        return _result("failed", f"rbsync could not run: {error}")
    plan = _parse_plan_output(planned.stdout, planned.stderr)
    if planned.returncode != 0 or not plan or plan.get("error"):
        message = ""
        if isinstance(plan, dict):
            message = str(plan.get("error") or "")
        if not message:
            message = _last_line(planned.stdout) or _last_line(planned.stderr) or "rbsync plan failed."
        status = "blocked" if planned.returncode == 2 else "failed"
        return _result(status, message, exit_code=planned.returncode)

    add = plan.get("add") if isinstance(plan.get("add"), list) else []
    remove = plan.get("remove") if isinstance(plan.get("remove"), list) else []
    not_in_collection = [str(item) for item in (plan.get("not_in_collection") or [])]
    missing_files = [str(item) for item in (plan.get("missing_files") or [])]
    unchanged = int(plan.get("unchanged") or 0)

    if not_in_collection or missing_files:
        pieces = []
        if not_in_collection:
            pieces.append(
                f"{len(not_in_collection)} track{'s' if len(not_in_collection) != 1 else ''} "
                "not yet in the Rekordbox collection"
            )
        if missing_files:
            pieces.append(
                f"{len(missing_files)} file{'s' if len(missing_files) != 1 else ''} missing on disk"
            )
        message = (
            "Import the playlist in Rekordbox once so those tracks join the collection, "
            "then sync again: " + "; ".join(pieces) + "."
        )
        return _result(
            "needs_import",
            message,
            added=len(add),
            removed=len(remove),
            unchanged=unchanged,
            not_in_collection=not_in_collection,
            missing_files=missing_files,
        )
    relocated = 0
    if remove and not allow_removals:
        if not _relocation_only(remove, path):
            return _result(
                "blocked",
                f"Automatic sync skipped: it would remove {len(remove)} track"
                f"{'s' if len(remove) != 1 else ''} from the Rekordbox playlist. "
                "Add the missing tracks to the manifest or sync manually with rbsync.",
                added=len(add),
                removed=len(remove),
                unchanged=unchanged,
            )
        relocated = len(remove)
    if not add and not remove and not plan.get("playlist", {}).get("create"):
        return _result("up_to_date", "Rekordbox playlist is already up to date.", unchanged=unchanged)
    if not plan.get("changed"):
        return _result("up_to_date", "Rekordbox playlist is already up to date.", unchanged=unchanged)

    apply_create = bool(plan.get("playlist", {}).get("create"))
    apply_command = _command_for(
        executable, "apply", name, path,
        create=apply_create, allow_untested=allow_untested, strict=True,
        json_output=False, db_path=db_path,
    )
    try:
        applied = subprocess.run(
            apply_command, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired:
        return _result("failed", "rbsync apply timed out.")
    except OSError as error:
        return _result("failed", f"rbsync could not run: {error}")
    if applied.returncode == 0:
        message = _last_line(applied.stdout) or "Rekordbox playlist updated."
        if "Already up to date" in str(applied.stdout or ""):
            return _result("up_to_date", "Rekordbox playlist is already up to date.", unchanged=unchanged)
        if relocated:
            message = f"{message} ({relocated} moved track location{'s' if relocated != 1 else ''})"
        return _result(
            "updated",
            message,
            added=len(add),
            removed=len(remove),
            unchanged=unchanged,
        )
    status = "blocked" if applied.returncode in {2, 3} else "failed"
    message = _last_line(applied.stdout) or _last_line(applied.stderr) or "rbsync apply failed."
    if applied.returncode == 3 and not allow_untested:
        message = (
            "Rekordbox version has not been verified with rbsync. Enable "
            "“Allow untested Rekordbox versions” in Settings → Connections to write anyway."
        )
    return _result(status, message, exit_code=applied.returncode)
