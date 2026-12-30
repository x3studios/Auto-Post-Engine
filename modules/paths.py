"""Path helpers shared by all modules.

The app works in two modes:
- Portable: files live next to the executable (or project folder in dev).
- Installed: if the program folder is read-only (e.g. Program Files),
  user data goes to %LOCALAPPDATA%/AutoPostEngine.
"""

import os
import sys


def app_dir():
    """Folder that holds the app files (exe folder when frozen)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _is_writable(path):
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".write_test")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def data_dir():
    """Writable folder for config, history, downloads and logs."""
    base = app_dir()
    if _is_writable(base):
        return base
    if os.name == "nt":
        fallback = os.path.join(
            os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "AutoPostEngine"
        )
    else:
        fallback = os.path.join(os.path.expanduser("~"), ".auto_post_engine")
    os.makedirs(fallback, exist_ok=True)
    return fallback


def resource_dirs():
    """Folders that may contain bundled tools and assets."""
    dirs = [os.path.join(app_dir(), "bin")]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(os.path.join(meipass, "bin"))
    dirs.append(os.path.join(os.path.dirname(__file__), "..", "bin"))
    return dirs


def find_binary(name):
    """Find a bundled binary, then fall back to PATH."""
    import shutil

    exe = name + (".exe" if os.name == "nt" else "")
    for folder in resource_dirs():
        candidate = os.path.join(folder, exe)
        if os.path.isfile(candidate):
            return os.path.abspath(candidate)
    return shutil.which(name)


def bundled_bin_dir():
    """Folder that contains a bundled ffmpeg, if one exists."""
    for folder in resource_dirs():
        exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
        if os.path.isfile(os.path.join(folder, exe)):
            return os.path.abspath(folder)
    return None
