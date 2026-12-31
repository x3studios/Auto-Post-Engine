import uuid
import json
import math
import os
import subprocess
import time

from modules.paths import find_binary


from functools import lru_cache


@lru_cache(maxsize=4)
def detect_encoder(ffmpeg):
    # A listed codec may still fail if the driver or device is missing.
    for codec in ("h264_nvenc", "h264_qsv", "h264_amf"):
        try:
            probe = subprocess.run([ffmpeg, "-nostdin", "-loglevel", "error", "-f", "lavfi",
                "-i", "color=size=1280x720:rate=30", "-frames:v", "1", "-c:v", codec,
                "-f", "null", "-"], timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if probe.returncode == 0:
                return codec
        except (OSError, subprocess.TimeoutExpired):
            continue
    return "libx264"


class VideoProcessor:
    SPEED_FACTOR = 1.25

    def __init__(self, output_dir=None):
        if output_dir is None:
            from modules.paths import data_dir
            output_dir = os.path.join(data_dir(), "processed")
        self.options = {}
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)
        self.last_error = None
        self.cancelled = False
        self.ffmpeg = find_binary("ffmpeg")
        self.ffprobe = find_binary("ffprobe")

    @staticmethod
    def _startupinfo():
        if os.name == "nt":
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            return si
        return None

    def cancel(self):
        self.cancelled = True

    def reset(self):
        self.cancelled = False
        self.last_error = None

    def _get_video_info(self, path):
        """Return (duration, width, height)."""
        try:
            cmd = [
                self.ffprobe, "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "format=duration:stream=width,height",
                "-of", "json", path,
            ]
            result = subprocess.run(
                cmd, capture_output=True, text=True,
                startupinfo=self._startupinfo(), timeout=30,
            )
            if result.returncode != 0:
                self.last_error = (result.stderr or "Could not read video.").strip().splitlines()[0]
                return 0, 0, 0
            data = json.loads(result.stdout or "{}")
            duration = float(data.get("format", {}).get("duration") or 0)
            streams = data.get("streams") or []
            if not streams:
                return 0, 0, 0
            width = int(streams[0].get("width") or 0)
            height = int(streams[0].get("height") or 0)
            return duration, width, height
        except Exception as e:
            self.last_error = str(e)
            return 0, 0, 0

    @staticmethod
    def _parse_time(time_str):
        try:
            h, m, s = time_str.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
        except Exception:
            return 0.0

    def _run_ffmpeg(self, cmd, progress):
        """Run FFmpeg and report progress via progress(fraction, message)."""
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            startupinfo=self._startupinfo(),
        )
        start = time.time()
        last_report = 0.0
        error_lines = []
        time_marker = "time="

        while True:
            if self.cancelled:
                try:
                    process.terminate()
                    process.wait(timeout=5)
                except Exception:
                    try:
                        process.kill()
                    except Exception:
                        pass
                try:
                    process.stderr.close()
                except Exception:
                    pass
                return False

            line = process.stderr.readline()
            if not line:
                if process.poll() is not None:
                    break
                continue

            stripped = line.strip()
            if stripped and time_marker not in stripped:
                error_lines.append(stripped)
                if len(error_lines) > 20:
                    error_lines.pop(0)

            idx = line.find(time_marker)
            if idx >= 0:
                token = line[idx + len(time_marker):].split()[0]
                if ":" in token:
                    now = time.time()
                    if now - last_report > 0.1:
                        last_report = now
                        progress(token, now - start)

        try:
            process.stderr.close()
        except Exception:
            pass
        if process.poll() != 0 and error_lines:
            self.last_error = " | ".join(error_lines[-3:])
        return process.poll() == 0

    def _build_filters(self, crop_vertical, speed_up):
        vf_parts = []
        af = None
        if speed_up:
            vf_parts.append(f"setpts=PTS/{self.SPEED_FACTOR}")
            af = f"atempo={self.SPEED_FACTOR}"
        if self.options.get("normalise"):
            af = ",".join(filter(None, [af, "loudnorm=I=-16:TP=-1.5:LRA=11"]))
        if crop_vertical and self.options.get("layout_mode")=="crop":
            vf_parts.append("scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1")
        elif crop_vertical:
            vf_parts.append(
                "scale=720:1280:force_original_aspect_ratio=decrease,"
                "pad=720:1280:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1"
            )
        return ",".join(vf_parts), af

    def segment_video(self, input_path, segment_duration=60, crop_vertical=True,
                      speed_up=False, progress_callback=None, keep_whole=False):
        self.last_error = None
        output_files = []

        def report(pct, msg):
            if progress_callback:
                progress_callback(pct, msg)

        try:
            if not self.ffmpeg or not self.ffprobe:
                self.last_error = "FFmpeg was not found. Reinstall the app."
                report(0, self.last_error)
                return []
            if not os.path.isfile(input_path):
                self.last_error = f"File not found: {os.path.basename(input_path)}"
                report(0, self.last_error)
                return []

            report(0, "Scanning video...")
            segment_duration = max(1, int(segment_duration))
            duration, _w, _h = self._get_video_info(input_path)
            if duration <= 0:
                self.last_error = self.last_error or "Could not read the video file."
                report(0, self.last_error)
                return []

            chunk_len_src = segment_duration * self.SPEED_FACTOR if speed_up else float(segment_duration)
            # A watch/share URL may describe a Short without /shorts/ in its path.
            if keep_whole or (0 < _w <= _h and duration <= 180):
                chunk_len_src = duration
            num_segments = max(1, math.ceil(duration / chunk_len_src))

            base_name = os.path.splitext(os.path.basename(input_path))[0]
            base_name = "".join(c for c in base_name if c.isalnum() or c in " _-").strip()[:40] or "video"

            run_id = uuid.uuid4().hex[:12]
            speed_note = " (1.25x speed)" if speed_up else ""
            report(3, f"Video length {int(duration)}s. Parts: {num_segments}{speed_note}")

            vf, af = self._build_filters(crop_vertical, speed_up)
            quality = str(self.options.get("quality","23"))
            if quality not in ("18","23","28"):
                quality = "23"
            cpu = ["-c:v","libx264","-preset","veryfast","-crf",quality]
            selected = self.options.get("encoder", "auto")
            if selected == "auto":
                selected = detect_encoder(self.ffmpeg)
                report(None, "Automatic encoder: " + selected)
            codec = {
                "h264_nvenc":["-c:v","h264_nvenc","-cq",quality],
                "h264_qsv":["-c:v","h264_qsv","-global_quality",quality],
                "h264_amf":["-c:v","h264_amf","-rc","cqp","-qp_i",quality,"-qp_p",quality],
            }.get(selected,cpu)
            start_overall = time.time()

            for i in range(num_segments):
                if self.cancelled:
                    report(0, "Cancelled.")
                    return []

                start_src = i * chunk_len_src
                if start_src >= duration:
                    break
                current_len_src = min(chunk_len_src, duration - start_src)
                current_part_len = current_len_src / self.SPEED_FACTOR if speed_up else current_len_src

                output_path = os.path.join(self.output_dir, f"{base_name}_{run_id}_part{i+1}.mp4")

                part_start = time.time()

                def part_progress(token, elapsed, i=i, current_part_len=current_part_len):
                    pts = self._parse_time(token)
                    pct = min(pts / current_part_len, 1.0) if current_part_len > 0 else 0.0
                    overall = int((i + pct) / num_segments * 100)
                    eta = int((current_part_len - pts) * (elapsed / pts)) if pts > 0 else 0
                    msg = f"Part {i+1}/{num_segments}  |  {int(pct * 100)}%  |  ETA {max(eta, 0)}s"
                    report(min(overall, 99), msg)

                cmd = [
                    self.ffmpeg, "-y", "-hide_banner",
                    "-ss", f"{start_src:.3f}", "-t", f"{current_len_src:.3f}",
                    "-i", input_path,
                    "-map", "0:v:0", "-map", "0:a:0?",
                ]
                if vf:
                    cmd.extend(["-vf", vf])
                if af:
                    cmd.extend(["-af", af])
                tail = [
                    "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k",
                    "-movflags", "+faststart",
                    output_path,
                ]

                ok = self._run_ffmpeg(cmd + codec + tail, part_progress)
                if not ok and not self.cancelled and codec != cpu:
                    report(None,"Hardware encoder unavailable. Switching to CPU.")
                    self.last_error = None
                    codec = cpu
                    ok = self._run_ffmpeg(cmd + codec + tail, part_progress)
                dt = time.time() - part_start

                if self.cancelled:
                    self._safe_remove(output_path)
                    report(0, "Cancelled.")
                    return []

                if ok and os.path.exists(output_path) and os.path.getsize(output_path) > 1024:
                    output_files.append(output_path)
                    if self.options.get("thumbnail"):
                        result = subprocess.run([self.ffmpeg,"-y","-loglevel","error","-i",output_path,
                            "-frames:v","1","-q:v","3",os.path.splitext(output_path)[0]+".jpg"],
                            startupinfo=self._startupinfo(),capture_output=True)
                        if result.returncode:
                            report(None,"Could not create thumbnail.")
                    report(
                        int((i + 1) / num_segments * 100),
                        f"Part {i+1}/{num_segments} done in {dt:.1f}s ({current_part_len:.1f}s long).",
                    )
                else:
                    self._safe_remove(output_path)
                    self.last_error = f"Part {i+1}/{num_segments} failed: {self.last_error or 'FFmpeg error'}"
                    report(0, self.last_error)
                    return []

            if len(output_files) != num_segments:
                self.last_error = self.last_error or "No video parts were produced."
                report(0, self.last_error)
                return []

            total = time.time() - start_overall
            report(100, f"Processing done in {total:.1f}s. {len(output_files)} part(s) ready.")
            return output_files

        except Exception as e:
            self.last_error = str(e)
            report(0, f"Processing error: {e}")
            return []

    @staticmethod
    def _safe_remove(path):
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
