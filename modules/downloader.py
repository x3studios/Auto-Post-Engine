import hashlib
import os
import time

from modules import transfers

from modules.paths import data_dir, bundled_bin_dir


def _fmt_bytes(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}"
        n /= 1024.0
    return ""


def _fmt_eta(seconds):
    try:
        seconds = int(seconds)
    except (TypeError, ValueError):
        return ""
    if seconds < 0:
        return ""
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


class VideoDownloader:
    def __init__(self, output_dir=None):
        self.output_dir = output_dir or os.path.join(data_dir(), "downloads")
        os.makedirs(self.output_dir, exist_ok=True)
        self.temp_dir = os.path.join(self.output_dir, "temp")
        os.makedirs(self.temp_dir, exist_ok=True)
        self.last_error = None
        self.last_title = None
        self.last_tags = ""
        self.cancelled = False

    def cancel(self):
        self.cancelled = True

    def reset(self):
        self.cancelled = False
        self.last_error = None
        self.last_title = None
        self.last_tags = ""

    @staticmethod
    def _unique_path(folder, filename):
        base, ext = os.path.splitext(filename)
        candidate = os.path.join(folder, filename)
        n = 1
        while os.path.exists(candidate):
            candidate = os.path.join(folder, f"{base} ({n}){ext}")
            n += 1
        return candidate

    def download_video(self, url, progress_callback=None):
        transfers.begin(url)
        result = None
        try:
            result = self._download(url, progress_callback)
            return result
        finally:
            if result:
                transfers.update(url, "Downloaded", 100)
            else:
                transfers.update(url, "Cancelled" if self.cancelled else "Failed")

    def _download(self, url, progress_callback):
        import yt_dlp
        self.last_error = None
        self.last_title = None
        self.last_tags = ""
        state = {"last": 0.0}

        def report(pct, msg):
            if progress_callback:
                progress_callback(pct, msg)

        def progress_hook(d):
            while (getattr(self,"blocked",lambda: False)() or transfers.paused(url)) and not self.cancelled:
                if not getattr(self,"active",lambda:True)():
                    self.cancelled = True
                    break
                time.sleep(.3)
            if self.cancelled:
                raise yt_dlp.utils.DownloadCancelled("Cancelled")

            status = d.get("status")
            if status == "downloading":
                now = time.time()
                if now - state["last"] < 0.15:
                    return
                state["last"] = now
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                done = d.get("downloaded_bytes") or 0
                pct = (done / total * 100.0) if total else 0.0
                parts = [f"Downloading {pct:.1f}%"]
                if done:
                    parts.append(_fmt_bytes(done))
                speed = d.get("speed")
                if speed:
                    parts.append(f"{_fmt_bytes(speed)}/s")
                eta = _fmt_eta(d.get("eta"))
                if eta:
                    parts.append(f"ETA {eta}")
                transfers.update(url, "Downloading", pct, "  ·  ".join(parts))
                report(pct, "  |  ".join(parts))
            elif status == "finished":
                transfers.update(url, "Preparing", 100)
                report(100, "Download complete. Preparing file...")

        ydl_opts = {
            "outtmpl": os.path.join(self.temp_dir, f"{hashlib.sha256(url.encode()).hexdigest()[:16]}-%(title).80B [%(id)s].%(ext)s"),
            # Prefer a single MP4 stream when available: no slow re-encode.
            "format": "bv*[ext=mp4][vcodec^=avc1]+ba[ext=m4a]/bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
            "merge_output_format": "mp4",
            "noplaylist": True,
            "ratelimit": (getattr(self, "rate", 0) * 1024**2) or None,
            "continuedl": True,
            "playlistend": 1,
            "quiet": True,
            "no_warnings": True,
            "no_color": True,
            "windowsfilenames": True,
            "trim_file_name": 120,
            "retries": 5,
            "fragment_retries": 5,
            "socket_timeout": 20,
            "concurrent_fragment_downloads": 4,
            "progress_hooks": [progress_hook],
        }
        ffmpeg_dir = bundled_bin_dir()
        if ffmpeg_dir:
            ydl_opts["ffmpeg_location"] = ffmpeg_dir

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                if not info:
                    self.last_error = "Could not read the video information."
                    return None

                # yt-dlp knows the real output path after merge.
                filename = None
                for item in info.get("requested_downloads") or []:
                    candidate = item.get("filepath")
                    if candidate and os.path.exists(candidate):
                        filename = candidate
                        break
                if not filename:
                    candidate = ydl.prepare_filename(info)
                    if os.path.exists(candidate):
                        filename = candidate
                    else:
                        base = os.path.splitext(candidate)[0]
                        for ext in (".mp4", ".mkv", ".webm"):
                            if os.path.exists(base + ext):
                                filename = base + ext
                                break
                if not filename or not os.path.exists(filename):
                    self.last_error = "Download finished but the file was not found."
                    return None

                final_name = self._unique_path(self.output_dir, os.path.basename(filename))
                os.replace(filename, final_name)
                import re
                self.last_tags = " ".join(dict.fromkeys(re.findall(r"(?<![\w#])#[\w]+",
                    (info.get("title") or "")+" "+(info.get("description") or ""))))[:400]
                self.last_title = info.get("title") or "Untitled"
                return final_name

        except yt_dlp.utils.DownloadCancelled:
            self.last_error = "Download cancelled."
            return None
        except yt_dlp.utils.DownloadError as e:
            self.last_error = f"Download error: {str(e).splitlines()[0][:200]}"
            return None
        except Exception as e:
            self.last_error = f"Download failed: {str(e).splitlines()[0][:200]}"
            return None

    def get_video_info(self, url):
        import yt_dlp
        try:
            with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True}) as ydl:
                info = ydl.extract_info(url, download=False)
                return {
                    "title": info.get("title", "Untitled"),
                    "duration": info.get("duration", 0),
                    "uploader": info.get("uploader", "Unknown"),
                }
        except Exception as e:
            self.last_error = str(e)
            return None
