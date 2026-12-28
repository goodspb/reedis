"""Where a key sits in the key tree: its name split into folders."""

SEPARATOR = b":"
# Deeper levels stay together in the last segment: nobody browses that deep, and Qt recurses per level.
MAX_FOLDER_DEPTH = 16


def split_key(key: bytes) -> list[bytes]:
    """Folder names, then the key's own; joined with ":" they are ``key`` again.

    Empty segments join a neighbour, so no folder is nameless: Django's default ``:1:name``
    (no KEY_PREFIX) is ``:1`` / ``name``.
    """
    segments: list[bytes] = []
    colons = b""  # of the empty segments since the last named one
    for part in key.split(SEPARATOR):
        if part:
            segments.append(colons + part)
            colons = b""
        else:
            colons += SEPARATOR
    if not segments:
        return [key]
    segments[-1] += colons
    if len(segments) > MAX_FOLDER_DEPTH:
        return [*segments[:MAX_FOLDER_DEPTH], SEPARATOR.join(segments[MAX_FOLDER_DEPTH:])]
    return segments
