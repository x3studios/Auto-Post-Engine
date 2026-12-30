"""Dialog titles and text in one place, built from live values.

Title, body, status-bar text and log text all come from the same notice,
so they can never disagree. Counts, versions, platform names and error
details are filled in at runtime.
"""

from dataclasses import dataclass


def plural(count, one, many=None):
    if count == 1:
        return f"1 {one}"
    return f"{count} {many or one + 's'}"


def clean_detail(detail, stage=""):
    """Keep the first line of an error and drop a repeated stage prefix."""
    text = str(detail or "").strip()
    if not text:
        return ""
    text = text.splitlines()[0].strip()
    if stage:
        for prefix in (
            f"{stage} failed:", f"{stage} error:",
            f"{stage} failed.", f"{stage} error.",
        ):
            if text.lower().startswith(prefix.lower()):
                text = text[len(prefix):].strip()
                break
    return text


@dataclass(frozen=True)
class Notice:
    kind: str          # info, success, warning, error, question
    title: str
    text: str
    detail: str = ""

    @property
    def status(self):
        """Short line for the status bar and the log."""
        if self.detail:
            return f"{self.title}: {self.detail}"
        return self.text.splitlines()[0]


# ---------------------------------------------------------------- queue

def invalid_link(url):
    return Notice(
        "warning", "Invalid link",
        f"This is not a valid link:\n{url}",
        detail=url,
    )


def duplicate_link(url):
    return Notice(
        "question", "Link already in history",
        f"This link is already in your history:\n{url}\n\nAdd it again?",
        detail=url,
    )


def queue_empty():
    return Notice(
        "info", "Queue is empty",
        "Add at least one YouTube link, then press Start.",
    )


# ---------------------------------------------------------------- history

def history_empty():
    return Notice(
        "info", "History is empty",
        "There are no history entries to clear yet.",
    )


def clear_history(count):
    return Notice(
        "question", "Clear history",
        f"Remove all {plural(count, 'entry', 'entries')} from history? "
        "This cannot be undone.",
    )


def history_cleared(count):
    return Notice(
        "success", "History cleared",
        f"Removed {plural(count, 'entry', 'entries')}.",
    )


def export_done(path):
    return Notice(
        "success", "History exported",
        f"History was saved to:\n{path}",
        detail=path,
    )


def export_failed(detail):
    reason = clean_detail(detail) or "The history file could not be saved."
    return Notice(
        "error", "History not exported",
        f"Could not save the history file.\n\n{reason}",
        detail=reason,
    )


def restore_queue(count):
    return Notice(
        "question", "Restore queue",
        f"A previous session stopped early. "
        f"Restore {plural(count, 'link', 'links')} to the queue?",
        detail=plural(count, "link", "links"),
    )


# ---------------------------------------------------------------- updates

def update_check_failed(detail):
    reason = clean_detail(detail) or "GitHub did not answer."
    return Notice(
        "error", "Update check failed",
        f"The app could not check for updates.\n\n{reason}",
        detail=reason,
    )


def up_to_date(version):
    return Notice(
        "info", "Up to date",
        f"You have the latest version ({version}).",
    )


def update_available(version, current):
    return Notice(
        "info", "Update available",
        f"Version {version} is available. You have version {current}.",
        detail=version,
    )


def update_download_failed(detail):
    reason = clean_detail(detail, "Download") or "The update file could not be downloaded."
    return Notice(
        "error", "Update download failed",
        reason,
        detail=reason,
    )


def update_cancelled():
    return Notice(
        "info", "Update cancelled",
        "The update download was cancelled.",
    )


# ---------------------------------------------------------------- jobs

def download_failed(detail):
    reason = clean_detail(detail, "Download") or "The video could not be downloaded."
    return Notice("error", "Download failed", reason, detail=reason)


def processing_failed(detail):
    reason = clean_detail(detail, "Processing") or "The video could not be split into parts."
    return Notice("error", "Processing failed", reason, detail=reason)


def upload_failed(platform, detail):
    reason = clean_detail(detail)
    for prefix in (f"{platform} upload failed:", f"{platform} upload error:", "Upload failed:"):
        if reason.lower().startswith(prefix.lower()):
            reason = reason[len(prefix):].strip()
            break
    reason = reason or "The upload did not finish."
    return Notice("error", f"{platform} upload failed", reason, detail=reason)


def batch_result(total, ok, failed, stopped, crashed):
    """Return (level, text) for the final status line of a batch."""
    if crashed:
        return "error", "Stopped by an unexpected error. See the Activity log."
    if stopped:
        if ok == 0 and failed == 0:
            return "info", "Stopped. No jobs were finished."
        return "info", f"Stopped. {ok} of {plural(total, 'job')} finished."
    if failed:
        return "error", f"Finished with errors. {failed} of {plural(total, 'job')} failed."
    if ok:
        return "success", f"Finished. {plural(ok, 'job')} done."
    return "info", "Finished. No jobs were run."
