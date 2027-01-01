# Auto Post Engine

<div align="center">

![Version](https://img.shields.io/badge/version-v0.6.2-blue?style=for-the-badge)
![Platform](https://img.shields.io/badge/Windows%2010%2F11-x64-0078D4?style=for-the-badge&logo=windows11&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green?style=for-the-badge)

**Manage videos and channel schedules on Windows. Publish to YouTube and TikTok.**

</div>

---

## Install on Windows

Download [Setup.exe](../../releases/latest/download/Setup.exe) for x64 Windows 10 version 2004 or newer. Setup includes the desktop runtimes, FFmpeg and FFprobe. You can run it offline, pause extraction and choose a dedicated installation folder. The progress bars show overall progress and the current component. Transfer speed refers to reading the offline bundle. Choose whether to create a shortcut, launch at sign-in and start in Advanced mode. Startup and Advanced are off on a fresh installation.

Use Setup.exe for manual installation. The built-in updater uses Update.exe and reuse.json when both installed media tools match the new release. A mismatch triggers a full download. GitHub also generates two source archives. For a checksum comparison, run `Get-FileHash .\Setup.exe` in PowerShell and compare with the Setup.exe entry in SHA256SUMS.txt.

## v0.6.2

Settings groups use compact, aligned controls with a stacked layout for narrow windows. Search accepts words in any order. The TikTok popup opens the main login page, and the installer ends with a blue Finish button.

## v0.6.0

The Windows build runs a Rust engine for queue edits, scheduling, recovery and worker supervision. It keeps the existing WinUI workspace. An isolated Python helper handles media, provider sign-in, analytics, updates and reports. It exits after idle time. The Windows package no longer requires the hidden Qt window. Close to tray keeps the native window hidden. Exit from the tray to stop the engine.

The first launch backs up an existing configuration to `config.before-060.json`. Back up the installation before changing versions. Unfinished calendar posts open in Review. Check the platform before permitting another attempt.

## Changes in v0.5.2

- **Accounts** shows the last verified connection. Sign in again to refresh provider details. Choose Edit to set a local name and picture. Sign out clears this service’s isolated browser profile across browsers for that slot on this device.
- **Queue** shows per-download progress, speed and ETA when available. Pause takes effect at the next download callback. Retry restarts a failed manual item with the displayed destination once the batch is idle.
- **Analytics** ranks videos by views, likes or comments. Point to or select a bar for details. Right-click charts, downloads, channels, account cards and calendar entries for related actions.
- **Calendar** suggests up to two local hours using mean lifetime views per platform. Each of two hours needs at least two measured posts. Choosing a time clears random delay. Review the date before scheduling.
- **Processing** defaults to Auto on new installations. Existing encoder choices are retained. Auto tests NVIDIA, Intel and AMD H.264 support on first use and falls back to CPU.
- **Diagnostics** includes recent exception types, frame names and exit codes when available. Review the queue after a crash. Check uncertain uploads on the platform before retrying.

## Using the Windows workspace

Choose **Customise** on Dashboard to arrange the cards. Use **Ctrl+K** to find commands, individual settings and page controls such as Posting window or Windows Hello, **Ctrl+F** for contextual search and **Alt+Left** or **Alt+Right** for page history. Recent videos can open the first retained output. A missing output offers a source copy instead.

Use **Queue order** with all filters cleared to reorder jobs by dragging. Pinned jobs come first. Right-click an item to change processing for that video. Save the selection or the whole queue as a playlist. Loading a playlist adds available videos to the manual queue and skips duplicates. Queue time estimates use the mean of the last twelve successful batches, weighted equally by batch.

Under **Settings → Windows integration**, enable the features you want. Windows Hello verifies access when the desktop window launches. It does not encrypt files or protect a window left open. The Ctrl+Alt+P shortcut requires the desktop process to be running. Explorer commands may be under **Show more options**. The efficiency switch applies to the hidden, idle desktop process. The hidden window keeps processing schedules.

**Advanced mode** exposes performance measurements and portable presets. A preset transfers the parallel download count, download retry count, bandwidth limit and number of random hashtags. It excludes accounts, posting permissions, file paths and schedules.

## Get started

1. In **Connect accounts**, choose YouTube, TikTok or both. Reopen **Accounts** later to connect another slot. Sign in through the compact provider window and wait for verification. Reopen Accounts whenever needed. The browser profile keeps the session. The app does not ask for your password.
2. In **Queue**, paste links supported by yt-dlp or select local videos. Hover a local file for a silent preview or choose **Play**. Windows media playback depends on installed codecs.
3. Select videos with Ctrl or Shift to edit titles, descriptions and hashtags together. Use `{title}` to retain the original title and `{part}` for part labels. A split video gets labels such as Part 1/3. Shorts, TikToks and square or portrait clips up to three minutes stay whole.
4. Verify the destination and account. YouTube defaults to Public. Change it in **Settings → Video defaults** before scheduling or starting a batch. Changing visibility also updates channel rules. Queue uses the verified services for the active slot and browser. With no connections it processes locally. With both connected it posts to both. Uploads require appropriate permissions to publish the source material.
5. Use **Settings** to sample hashtags from hashtags.txt, edit your theme or enable additional automation controls. Optional clipboard detection looks for HTTPS links and waits for your approval before adding them.

If a job is interrupted, check the posting destination before resuming. The app restores the manual queue for review. Downloads support partial files where the server allows them. Retries apply to downloads. An uncertain publish is held for review to avoid duplicates.

## Scheduling

- **Channels** follows YouTube channels, Shorts tabs or TikTok profiles. Pick newest or random unseen videos from up to 100 recent entries. Review is enabled initially. Open **Rules** to configure filters, limits, account and automatic posting. A positive queue refill target moves review items into the manual queue without starting a batch.
- **Calendar** posts one whole video per entry. Custom uses a specific time. Other presets select a random time in the configured window on the matching day. Optional jitter adds up to the selected minutes, which can move a post beyond the window.
- Daily calendar limits cover attempts per platform, including failures. Channel rules and manual batches are separate. Quiet hours defer publishing. Calendar posts more than 15 minutes late can catch up, skip or reschedule to the next occurrence of their local time.
- **Close to system tray** lets the per-user worker run independently of the window while you are signed in. Use Exit to end the worker. The worker cannot publish while the machine is asleep or signed out. **Stay awake during jobs** is off by default.
- A watch folder adds stable files to the queue once per path. Metered data or low battery can pause downloads. A one-hour override is available. Parallel downloads use separate metadata and share the configured speed budget.

## Platform analytics

Set the user environment variable `APE_YOUTUBE_API_KEY` for the YouTube Data API or `APE_TIKTOK_TOKEN` for an authorised TikTok user token with `video.list` scope. Restart the app and paste published links into Analytics, one per line. Choose **Refresh metrics**. Analytics does not use browser cookies. Do not put tokens in the link box.

One refresh accepts up to 50 YouTube and 20 TikTok videos. The latest successful results are cached locally. Unavailable metrics appear as a dash. Posting-hour comparisons use average lifetime views across at least two videos in each of at least two local publication hours per platform. Video age and audience differences can affect these figures.

Analytics is available in both modes. Filters compare videos published during the current and preceding periods using lifetime engagement, not daily view increments. Engagement is likes plus comments divided by views. Growth uses daily observations of public YouTube counts or authorised TikTok counts. TikTok may require additional user.info.basic and user.info.stats scopes. Uploads are linked only when the platform returns a confirmed video link. If no link appears, add it manually. Reports export the selected video rows. Optional hourly refresh uses the saved links.

## Maintenance and privacy

Advanced mode provides backups, diagnostics, dependency version checks, repair and rollback. Store backups securely because settings, URLs and posting history are private. Automatic cleanup removes temporary download files older than seven days. Repair downloads and verifies the matching installer. The Windows app checks GitHub automatically at most once per day when enabled. Manual checks have a 60-second cooldown after any check, including after restarting. Beta selection includes prereleases when available. Opt-in idle installation applies verified updates when no job is active. Back up before a rollback. Older builds may not recognise newer data.

Use **Settings → Uninstall**, select any data you want removed and type `UNINSTALL`. The Windows Apps uninstaller also allows selective removal. Backups, exported reports and originals outside the app folder are separate.

## Build from source

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

The Python command starts the legacy development UI. The Windows release uses native WinUI 3 for the main app and its dialogs. Build the Rust engine with stable Rust and Cargo after running `python installer/branding.py` with Pillow installed. To build the native desktop, follow the Windows release workflow with the .NET 8 SDK, Windows SDK, Visual Studio C++ x64 build tools and Inno Setup. The workflow bundles the engine, Windows App SDK and .NET runtime.

FFmpeg must be in `bin\` or in `PATH` for development runs.
The Windows release workflow runs tests, builds the offline installer, then publishes them with matching source and checksums. It runs when release notes change on main or by manual dispatch.

## Project layout

```
native/                    WinUI 3 workspace
engine/                    Rust queue, calendar, IPC and recovery
media_service.py           Python provider and FFmpeg helper
gui/bridge.py              Legacy desktop adapter
modules/planner.py         Calendar and daily limits
modules/insights.py        Authorised API metrics
main.py                    Legacy development entry point
gui/app.py                 Worker pipeline and legacy development UI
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

## Icons

[Navigation and Fluency icons by Icons8](https://icons8.com/icons/fluency) are provided under the [Icons8 license](https://icons8.com/license), separately from the source code.

## License

MIT - see [LICENSE](LICENSE).
