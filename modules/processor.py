import json
import math
import os
import subprocess
import time

from modules.paths import find_binary


class VideoProcessor:
    SPEED_FACTOR = 1.25

    def __init__(self, output_dir=None):
        if output_dir is None:
            from modules.paths import data_dir
            output_dir = os.path.join(data_dir(), "processed")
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
        if crop_vertical:
            vf_parts.append(
                "scale=720:1280:force_original_aspect_ratio=decrease,"
                "pad=720:1280:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1"
            )
        return ",".join(vf_parts), af

    def segment_video(self, input_path, segment_duration=60, crop_vertical=True,
                      speed_up=False, progress_callback=None):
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
            num_segments = max(1, math.ceil(duration / chunk_len_src))

            base_name = os.path.splitext(os.path.basename(input_path))[0]
            base_name = "".join(c for c in base_name if c.isalnum() or c in " _-").strip()[:40] or "video"

            speed_note = " (1.25x speed)" if speed_up else ""
            report(3, f"Video length {int(duration)}s. Parts: {num_segments}{speed_note}")

            vf, af = self._build_filters(crop_vertical, speed_up)
            start_overall = time.time()

            for i in range(num_segments):
                if self.cancelled:
                    report(0, "Cancelled.")
                    return output_files

                start_src = i * chunk_len_src
                if start_src >= duration:
                    break
                current_len_src = min(chunk_len_src, duration - start_src)
                if current_len_src < 1.0:
                    continue
                current_part_len = current_len_src / self.SPEED_FACTOR if speed_up else current_len_src

                output_path = os.path.join(self.output_dir, f"{base_name}_part{i+1}.mp4")

                # Skip a part that was already rendered in a previous run.
                if os.path.exists(output_path) and os.path.getsize(output_path) > 1024:
                    output_files.append(output_path)
                    report(int((i + 1) / num_segments * 100), f"Part {i+1}/{num_segments} already done.")
                    continue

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
                cmd.extend([
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
                    "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k",
                    "-movflags", "+faststart",
                    output_path,
                ])

                ok = self._run_ffmpeg(cmd, part_progress)
                dt = time.time() - part_start

                if self.cancelled:
                    self._safe_remove(output_path)
                    report(0, "Cancelled.")
                    return output_files

                if ok and os.path.exists(output_path) and os.path.getsize(output_path) > 1024:
                    output_files.append(output_path)
                    report(
                        int((i + 1) / num_segments * 100),
                        f"Part {i+1}/{num_segments} done in {dt:.1f}s ({current_part_len:.1f}s long).",
                    )
                else:
                    self._safe_remove(output_path)
                    report(None, f"Part {i+1}/{num_segments} failed: {self.last_error or 'FFmpeg error'}")

            if not output_files:
                self.last_error = self.last_error or "No video parts were produced."
                report(0, self.last_error)
                return []

            total = time.time() - start_overall
            report(100, f"Processing done in {total:.1f}s. {len(output_files)} part(s) ready.")
            return output_files

        except Exception as e:
            self.last_error = str(e)
            report(0, f"Processing error: {e}")
            return output_files

    @staticmethod
    def _safe_remove(path):
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
