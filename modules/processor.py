import os
import math
import subprocess
import json
import time
import re
import shutil

# Direct FFmpeg Engine - Maximum Speed, Zero Fluff

class VideoProcessor:
    SPEED_FACTOR = 1.25

    def __init__(self, output_dir="processed"):
        self.output_dir = output_dir
        self.last_error = None
        self.cancelled = False
        os.makedirs(output_dir, exist_ok=True)

        # Locate binaries (bundled first, then system PATH)
        project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
        bin_path = os.path.join(project_root, 'bin')
        self.ffmpeg = self._resolve_binary(bin_path, 'ffmpeg')
        self.ffprobe = self._resolve_binary(bin_path, 'ffprobe')

    @staticmethod
    def _resolve_binary(bin_path, name):
        exe = name + ('.exe' if os.name == 'nt' else '')
        bundled = os.path.join(bin_path, exe)
        if os.path.exists(bundled):
            return bundled
        return shutil.which(name) or bundled

    @staticmethod
    def _startupinfo():
        if os.name == 'nt':
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            return si
        return None

    def cancel(self):
        self.cancelled = True

    def reset(self):
        self.cancelled = False

    def _get_video_info(self, path):
        """Get duration and dimensions instantly via ffprobe."""
        try:
            cmd = [
                self.ffprobe,
                "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "format=duration:stream=width,height",
                "-of", "json",
                path
            ]
            result = subprocess.run(
                cmd, capture_output=True, text=True,
                startupinfo=self._startupinfo(), timeout=30
            )
            if result.returncode != 0:
                self.last_error = (result.stderr or "ffprobe failed").strip()
                return 0, 0, 0

            data = json.loads(result.stdout or "{}")
            duration = float(data.get('format', {}).get('duration') or 0)
            streams = data.get('streams') or []
            if not streams:
                return 0, 0, 0
            width = int(streams[0].get('width') or 0)
            height = int(streams[0].get('height') or 0)
            return duration, width, height
        except Exception as e:
            self.last_error = str(e)
            return 0, 0, 0

    def _parse_time(self, time_str):
        """Convert HH:MM:SS.mm to seconds."""
        try:
            parts = time_str.split(':')
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        except Exception:
            return 0.0

    def _monitor_ffmpeg(self, cmd, part_num, total_parts, duration, report):
        """Run FFmpeg and parse stderr for real-time progress."""
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding='utf-8',
            errors='replace',
            startupinfo=self._startupinfo()
        )

        # Regex for time=00:00:00.00
        time_pattern = re.compile(r"time=(\d+:\d{2}:\d{2}(?:\.\d+)?)")

        start_real = time.time()
        last_report = 0
        error_lines = []

        # Colors (HTML)
        C_WHITE = "#FFFFFF"
        C_DIM = "#888888"
        C_ACCENT = "#0078D4"

        while True:
            # Check if user cancelled
            if self.cancelled:
                try:
                    process.terminate()
                    process.wait(timeout=5)
                except Exception:
                    try:
                        process.kill()
                    except Exception:
                        pass
                return False

            line = process.stderr.readline()
            if not line:
                if process.poll() is not None:
                    break
                continue

            stripped = line.strip()
            if stripped and "time=" not in stripped:
                error_lines.append(stripped)
                if len(error_lines) > 20:
                    error_lines.pop(0)

            match = time_pattern.search(line)
            if match and duration > 0:
                current_pts = self._parse_time(match.group(1))
                now = time.time()

                # Throttle updates (max 20 per second for smooth visuals)
                if now - last_report > 0.05:
                    pct = min(int((current_pts / duration) * 100), 100)

                    # Calculate ETA
                    elapsed = now - start_real
                    if current_pts > 0:
                        rate = elapsed / current_pts
                        remaining = duration - current_pts
                        eta = int(remaining * rate)
                    else:
                        eta = 0

                    msg = (
                        f"<span style='color:{C_WHITE}'>Part {part_num}</span> "
                        f"<span style='color:{C_DIM}'>|</span> "
                        f"<span style='color:{C_ACCENT}'>{pct}%</span> "
                        f"<span style='color:{C_DIM}'>|</span> "
                        f"<span style='color:{C_DIM}'>ETA: {eta}s left</span>"
                    )
                    report(None, msg)
                    last_report = now

        try:
            process.stderr.close()
        except Exception:
            pass

        if process.poll() != 0 and error_lines:
            self.last_error = " | ".join(error_lines[-3:])
        return process.poll() == 0

    def _build_filters(self, crop_vertical, speed_up):
        """Return (video_filter, audio_filter) for the current options."""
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

    def segment_video(self, input_path, segment_duration=60, crop_vertical=True, speed_up=False, progress_callback=None):
        self.last_error = None
        self.cancelled = False
        output_files = []
        part_times = []

        def report(pct, msg):
            if progress_callback:
                progress_callback(pct, msg)

        # Colors (HTML)
        C_WHITE = "#FFFFFF"
        C_DIM = "#888888"
        C_GREEN = "#107C10"

        try:
            report(0, "Scanning video...")

            if not os.path.exists(input_path):
                self.last_error = f"File not found: {input_path}"
                report(0, f"Error: {self.last_error}")
                return []

            segment_duration = max(1, int(segment_duration))
            duration, w, h = self._get_video_info(input_path)

            if duration <= 0:
                self.last_error = self.last_error or "Could not read video file."
                report(0, "Error: Could not read video file.")
                return []

            # If we speed up, grab 1.25x more source content to fill the same slot
            chunk_len_src = segment_duration * self.SPEED_FACTOR if speed_up else float(segment_duration)
            num_segments = max(1, math.ceil(duration / chunk_len_src))

            base_name = os.path.splitext(os.path.basename(input_path))[0]
            base_name = "".join(c for c in base_name if c.isalnum() or c in " _-").strip()[:30] or "video"

            report(5, f"Source: {int(duration)}s | Parts: {num_segments} {'(1.25x Speed)' if speed_up else ''}")

            vf, af = self._build_filters(crop_vertical, speed_up)
            start_overall = time.time()

            for i in range(num_segments):
                if self.cancelled:
                    report(0, "Cancelled.")
                    return []

                start_time_src = i * chunk_len_src
                if start_time_src >= duration:
                    break

                current_len_src = min(chunk_len_src, duration - start_time_src)
                if current_len_src < 1.0:
                    continue

                current_part_len = current_len_src / self.SPEED_FACTOR if speed_up else current_len_src

                output_filename = f"{base_name}_part{i+1}.mp4"
                output_path = os.path.join(self.output_dir, output_filename)

                # Smart Skip: Check if valid file exists
                if os.path.exists(output_path) and os.path.getsize(output_path) > 1024:
                    report(None, f"Part {i+1} Exists - Skipping Render")
                    output_files.append(output_path)
                    continue

                part_start = time.time()
                report(None, f"Part {i+1} Starting...")

                cmd = [
                    self.ffmpeg, "-y", "-hide_banner",
                    "-ss", f"{start_time_src:.3f}",
                    "-t", f"{current_len_src:.3f}",
                    "-i", input_path,
                    "-map", "0:v:0", "-map", "0:a:0?",
                ]

                if vf:
                    cmd.extend(["-vf", vf])
                if af:
                    cmd.extend(["-af", af])

                cmd.extend([
                    "-c:v", "libx264",
                    "-preset", "ultrafast",
                    "-crf", "23",
                    "-pix_fmt", "yuv420p",
                    "-c:a", "aac",
                    "-b:a", "128k",
                    "-movflags", "+faststart",
                    output_path
                ])

                success = self._monitor_ffmpeg(cmd, i + 1, num_segments, current_part_len, report)
                dt = time.time() - part_start

                if self.cancelled:
                    report(0, "Cancelled.")
                    return []

                if success and os.path.exists(output_path) and os.path.getsize(output_path) > 1024:
                    part_times.append(dt)
                    msg = (
                        f"<span style='color:{C_WHITE}'>Part {i+1} Complete</span> "
                        f"<span style='color:{C_DIM}'>|</span> "
                        f"<span style='color:{C_GREEN}'>100%</span> "
                        f"<span style='color:{C_DIM}'>|</span> "
                        f"<span style='color:{C_WHITE}'>{dt:.1f}s</span> "
                        f"<span style='color:{C_DIM}'>|</span> "
                        f"<span style='color:{C_DIM}'>Length: {current_part_len:.1f}s</span>"
                    )
                    report(None, msg)
                    output_files.append(output_path)
                else:
                    # Remove incomplete output so it is not uploaded
                    try:
                        if os.path.exists(output_path):
                            os.remove(output_path)
                    except Exception:
                        pass
                    report(None, f"Part {i+1} Failed" + (f": {self.last_error}" if self.last_error else ""))

                # Update Overall Bar
                overall_pct = int(10 + ((i + 1) / num_segments) * 90)
                report(min(overall_pct, 100), None)

            if not output_files:
                if not self.last_error:
                    self.last_error = "No parts were produced."
                report(0, f"Error: {self.last_error}")
                return []

            # FINAL SUMMARY
            total_time = time.time() - start_overall
            avg_time = sum(part_times) / len(part_times) if part_times else 0
            summary = f"Done! Total: {total_time:.1f}s | Avg: {avg_time:.1f}s/part"
            report(100, summary)

            return output_files

        except Exception as e:
            self.last_error = str(e)
            report(0, f"Error: {e}")
            return output_files
