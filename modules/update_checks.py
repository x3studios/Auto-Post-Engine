"""Reserve GitHub checks on the single worker event thread, before network I/O."""
import math

MANUAL_SECONDS = 60
AUTO_SECONDS = 24 * 60 * 60


def remaining(last, now, automatic=False):
    interval = AUTO_SECONDS if automatic else MANUAL_SECONDS
    if not isinstance(last, (int, float)) or last <= 0 or last > now:
        return 0
    return max(0, math.ceil(interval - (now - last)))


def reserve(plan, now, automatic=False):
    wait = remaining(plan.get("lastReleaseCheck", 0), now, automatic)
    if not wait:
        plan.set("lastReleaseCheck", now)
    return wait
