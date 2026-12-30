"""Update checker and updater for Auto Post Engine.

Checks the latest release on GitHub. Installed copies download the new
installer and run it silently. Portable copies download the new ZIP.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

from modules.paths import app_dir

GITHUB_REPO = "x3studios/Auto-Post-Engine"
API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"
USER_AGENT = "AutoPostEngine-Updater"


class UpdateError(Exception):
    pass


def parse_version(text):
    """Turn 'v0.0.6' or '0.0.6' into a comparable tuple."""
    numbers = [int(n) for n in re.findall(r"\d+", str(text or ""))[:4]]
    while len(numbers) < 3:
        numbers.append(0)
    return tuple(numbers)


def is_newer(latest, current):
    return parse_version(latest) > parse_version(current)


def check_for_update(current_version, timeout=10):
    """Return release info when a newer version exists, else None."""
    request = urllib.request.Request(
        API_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"{USER_AGENT}/{current_version}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise UpdateError(f"GitHub returned error {e.code}.") from e
    except Exception as e:
        raise UpdateError(f"Could not reach GitHub: {str(e).splitlines()[0][:120]}") from e

    if not isinstance(data, dict):
        raise UpdateError("Unexpected answer from GitHub.")

    tag = str(data.get("tag_name") or "").strip()
    version = tag.lstrip("vV") or str(data.get("name") or "").strip()
    if not version:
        raise UpdateError("The latest release has no version number.")
    if not is_newer(version, current_version):
        return None

    setup_url = None
    portable_url = None
    for asset in data.get("assets") or []:
        name = str(asset.get("name") or "").lower()
        url = asset.get("browser_download_url")
        if not url:
            continue
        if name.endswith("setup.exe") and not setup_url:
            setup_url = url
        elif name.endswith(".zip") and "portable" in name and not portable_url:
            portable_url = url

    return {
        "version": version,
        "tag": tag or f"v{version}",
        "notes": str(data.get("body") or "").strip(),
        "page_url": str(data.get("html_url") or RELEASES_URL),
        "setup_url": setup_url,
        "portable_url": portable_url,
    }


def is_frozen():
    return bool(getattr(sys, "frozen", False))


def is_installed():
    """True when the app runs from an Inno Setup install folder."""
    if not is_frozen() or os.name != "nt":
        return False
    base = app_dir()
    return os.path.isfile(os.path.join(base, "unins000.exe")) or \
        os.path.isfile(os.path.join(base, "unins000.dat"))


def is_portable():
    return is_frozen() and not is_installed()


def download_update(url, dest_path, progress_callback=None, cancel_check=None):
    """Download url to dest_path. Returns True on success."""
    if not url:
        raise UpdateError("There is no download for this update.")
    folder = os.path.dirname(dest_path) or "."
    os.makedirs(folder, exist_ok=True)
    tmp_path = dest_path + ".part"
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=30) as response:
            try:
                total = int(response.headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                total = 0
            done = 0
            last_report = 0
            with open(tmp_path, "wb") as f:
                while True:
                    if cancel_check and cancel_check():
                        raise UpdateError("Update cancelled.")
                    chunk = response.read(128 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if progress_callback and (done - last_report > 256 * 1024 or done == total):
                        last_report = done
                        progress_callback(done, total)
        os.replace(tmp_path, dest_path)
        if progress_callback:
            size = os.path.getsize(dest_path)
            progress_callback(size, size)
        return True
    except UpdateError:
        _remove_quiet(tmp_path)
        raise
    except Exception as e:
        _remove_quiet(tmp_path)
        raise UpdateError(f"Download failed: {str(e).splitlines()[0][:150]}") from e


def _remove_quiet(path):
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def temp_installer_path(version):
    return os.path.join(tempfile.gettempdir(), f"AutoPostEngine-{version}-Setup.exe")


def downloads_path(filename):
    folder = os.path.join(os.path.expanduser("~"), "Downloads")
    if not os.path.isdir(folder):
        folder = tempfile.gettempdir()
    return os.path.join(folder, filename)


def launch_installer(installer_path, relaunch_exe=None):
    """Close this app, install the update silently, then start the app again."""
    if os.name != "nt" or not os.path.isfile(installer_path):
        return False
    lines = [
        "@echo off",
        f'start "" /wait "{installer_path}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART',
    ]
    if relaunch_exe and os.path.isfile(relaunch_exe):
        lines.append(f'start "" "{relaunch_exe}"')
    script = os.path.join(tempfile.gettempdir(), "ape_update.cmd")
    try:
        with open(script, "w", encoding="utf-8") as f:
            f.write("\r\n".join(lines) + "\r\n")
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | \
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | \
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(["cmd.exe", "/c", script], creationflags=flags, close_fds=True)
        return True
    except Exception:
        return False
