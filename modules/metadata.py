"""Shared by the caption preview, worker and browser verification."""


def clean_text(value):
    return " ".join((value or "").split())


def resolve_title(source, override=""):
    title = clean_text(source) or "Untitled"
    return clean_text(override).replace("{title}", title) or title


def with_tags(text, tags):
    words = clean_text(text).split()
    seen = {word.casefold() for word in words}
    for tag in clean_text(tags).split():
        tag = tag.lstrip("#")
        if tag and ("#" + tag).casefold() not in seen:
            words.append("#" + tag)
            seen.add(("#" + tag).casefold())
    return " ".join(words)


def part_title(title, number, total, limit=None):
    suffix = f" (Part {number}/{total})" if total > 1 else ""
    if limit:
        title = title[:limit - len(suffix)].rstrip()
    return title + suffix


def make_caption(title, number, total, tags):
    return with_tags(part_title(title, number, total), tags)
