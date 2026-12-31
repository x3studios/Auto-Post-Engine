"""Resolve the manual queue destination for one isolated sign-in profile."""


def destination(accounts, slot, browser):
    youtube = f"youtube · {slot} · {browser}" in accounts
    tiktok = f"tiktok · {slot} · {browser}" in accounts
    if youtube and tiktok:
        return "both"
    if youtube:
        return "youtube"
    return "tiktok" if tiktok else "none"
