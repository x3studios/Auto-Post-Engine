# Auto Post Engine

<div align="center">

![Version](https://img.shields.io/badge/version-v0.1.0-blue?style=for-the-badge)
![Platform](https://img.shields.io/badge/Windows%2010%2F11-x64-0078D4?style=for-the-badge&logo=windows11&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green?style=for-the-badge)

**Manage videos and channel schedules on Windows. Publish to YouTube and TikTok.**

</div>

---

## Install (recommended)

1. Open the [Releases](../../releases/latest) page.
2. Download **AutoPostEngine-0.1.0-Setup.exe**.
3. Run the small online installer. It downloads and verifies the video tools and desktop app. The two progress bars show total progress and the current component.
4. Start **Auto Post Engine** from the Start Menu or Desktop.

No Python. No terminal. FFmpeg is included.

## First launch

Choose a browser and account slot. Open **YouTube Studio** or **TikTok** and sign in directly on the website. Setup checks the session and closes that browser window. Choose your manual queue destination and YouTube visibility, or keep **Process only**. Setup never publishes a video or changes a channel schedule.

**Skip setup** keeps your current settings. Reopen **Account setup** from Dashboard or Settings any time. Sign-ins remain in the local browser profile even if you cancel the wizard.

## Portable version

1. Download **AutoPostEngine-0.1.0-portable-win64.zip** from Releases.
2. Unzip it to a folder.
3. Run `AutoPostEngine.exe`.

In portable mode, settings, history, downloads, and logs stay in the same folder.

## Windows workspace

The x64 release runs on Windows 10 version 2004 and later. The main workspace uses WinUI 3 with Windows accent colours, Mica on supported systems and a fallback surface elsewhere. Select **Settings** to follow your system theme or choose light or dark. Advanced editors, sign-in and update prompts use the existing PySide6 interface.

- **Dashboard** shows upcoming posts, channel checks, the last verification of each browser account slot, queue size, posted sources and failed batches. Verification timestamps do not guarantee a session is still signed in.
- **Queue** accepts local videos and links supported by yt-dlp. Right-click a row to load a thumbnail, prioritise or remove it. Local thumbnails load automatically. Select the destination, visibility and account before starting. New installations default to processing only.
- **Channels** follows YouTube channels, Shorts tabs and TikTok profiles. New rules here send items to the review inbox. Open **Advanced rules** to enable automatic uploads, filters and source limits.
- **Calendar** schedules a whole video for YouTube or TikTok. Select a time and an optional random delay, sampled once between zero and the chosen minutes. Drag a pending entry to a new day to keep its time. Daily calendar limits count attempts per destination, independently of manual batches and channel checks. Overdue entries run when capacity is available. Check the destination before re-adding an interrupted post.
- **History** includes recent batch outcomes. Open Search or export for the full per-source history.
- **Settings** controls automatic update checks, tray operation, notifications and calendar limits. Keep the app running for schedules. Uninstall preserves videos, browser profiles and local history.

## Platform analytics

Set the user environment variable `APE_YOUTUBE_API_KEY` for the YouTube Data API or `APE_TIKTOK_TOKEN` for an authorised TikTok user token with `video.list` scope. Restart the app and paste published links into Analytics, one per line. Choose **Refresh metrics**. Analytics does not use browser cookies. Do not put tokens in the link box.

One refresh accepts up to 50 YouTube and 20 TikTok videos. The latest successful results are cached locally. Unavailable metrics appear as a dash. Posting-hour comparisons use average lifetime views across at least two videos in each of at least two local publication hours per platform. Video age and audience differences can affect these figures.

## Video and text tools

Choose padding or centre crop, quality, audio normalisation, thumbnails and CPU or compatible hardware encoding. If hardware encoding fails, processing retries on CPU. Auto-delete never removes local originals. Use `{title}` and `{part}` in YouTube descriptions. Local drafting requires a running Ollama instance and an installed model. The app sends the entered brief to localhost only and displays the draft for approval.

## How to use

1. **Add links** - Paste supported yt-dlp video links or import local files and press Enter (or click **Add**).
2. **Choose what to do** - Select **YouTube**, **TikTok**, **YouTube + TikTok**, or **Process only**. Set part length, vertical 9:16, speed, gap between jobs, and auto-delete.
3. **Optional details** - Set a title, hashtags, and YouTube visibility (Public, Unlisted, Private).
4. Press **Start**.

On the first upload, a browser window opens. Sign in to TikTok or Google once. The app remembers the session by using a separate browser profile. **The app never stores your password.**

Use **Pause** to pause between steps, and **Stop** to cancel the current job. History shows all finished jobs. **Export to TXT** saves a copy.

## Follow channels

Open **Channels** and enter a YouTube channel URL, `@handle`, a YouTube channel's `/shorts` tab or a TikTok profile URL. Choose newest or random unseen from up to 100 recent entries. Separate YouTube video and Shorts feeds can be followed. History and the manual queue exclude previously seen videos.

Select an interval and destination, then **Follow and schedule**. Processing only is the default. Uploads use your signed-in browser sessions. Only repost material you have permission to use. Queue processing options, hashtags, YouTube visibility and templates such as `Highlights · {title}` are saved when following. A fixed title applies to one manual batch. Unfollow and add again to change settings.

Keep the app running. Select **Run now** for an immediate check. Missed intervals result in a single check. Failed or interrupted jobs pause that schedule. Check the destination before resuming to avoid duplicate posts. Feed availability depends on the source site and yt-dlp support.

Shorts and TikTok links stay whole. Square or vertical clips up to three minutes also stay in one piece. The fit and speed controls still apply.

## Updates

Open **Settings** and click **Check for updates**. The app also checks when it starts. If a new version is ready, click **Download and install**. The installer runs silently and the app starts again. To turn off the startup check, switch off **Check automatically**. Portable copies download the new ZIP to your Downloads folder.

## Features

- Upload to **YouTube** (YouTube Studio), **TikTok**, or both
- Fast downloads: MP4 streams, parallel fragments, retries, no slow re-encode
- Split videos into TikTok/Shorts-ready parts
- Optional 9:16 vertical fit and 1.25x speed
- Pause, stop, and queue recovery
- History with text export
- Self-updater: checks GitHub at startup and installs new versions
- Clean dark UI with a solid background, clear controls, and smooth animations
- Dialog titles, text, and status lines always match the action
- No stored passwords, keys, or tokens

## Build from source

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

The Python command starts the standalone advanced editor. To build the native desktop, follow the Windows release workflow with the .NET 8 SDK, Windows SDK and Inno Setup. The workflow bundles the engine, Windows App SDK and .NET runtime.

FFmpeg must be in `bin\` or in `PATH` for development runs.
The Windows release workflow runs tests, builds the installer and portable files, then publishes them with matching source and checksums. It runs when release notes change on main or by manual dispatch.

## Project layout

```
native/                    WinUI 3 workspace
gui/bridge.py              Desktop worker adapter
modules/planner.py         Calendar and daily limits
modules/insights.py        Authorised API metrics
main.py                    Video worker entry point
gui/app.py                 PySide6 UI
modules/downloader.py      Supported URL downloads (yt-dlp)
modules/processor.py       FFmpeg splitting and 9:16 fit
modules/youtube_uploader.py  YouTube upload (Selenium)
modules/uploader.py        TikTok upload (Selenium)
modules/browser.py         Shared browser session
modules/database.py        History (SQLite)
modules/state_manager.py   Queue recovery
modules/updater.py         Update check and silent install
modules/paths.py           Portable/installed data paths
installer/                 Inno Setup script
.github/workflows/         Release build
```

## Troubleshooting

- **Sign-in times out** - Sign in fully in the browser window. Keep the window open while the app waits.
- **Browser does not start** - Install Chrome, Edge, or Brave. Pick the browser in Settings.
- **FFmpeg missing** - Use the installer, or put `ffmpeg.exe` and `ffprobe.exe` in `bin\`.
- **Data location** - Open **Settings > Storage > Open data folder**.

## Disclaimer

Use this tool only for content you own or have permission to use, and follow the terms of service of YouTube and TikTok.

## License

MIT - see [LICENSE](LICENSE).
