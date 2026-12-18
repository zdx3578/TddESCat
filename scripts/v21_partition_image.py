"""Rebind an entire translated role before admitting any colour partition."""


def partition_image(term, frame, old, new, image):
    palette = term["palette"]
    if (not isinstance(palette, list) or len(palette) < 2
            or any(type(c) is not int or not 0 <= c < 16 for c in palette)
            or palette != sorted(set(palette)) or old not in palette or new in palette):
        raise ValueError("Invalid predecessor palette for support image")
    covered = set()
    result = set()
    for x, y in image:
        if not (0 <= y < len(frame) and 0 <= x < len(frame[y])):
            return set()
        color = frame[y][x]
        if color not in palette:
            return set()
        covered.add(color)
        if color == old:
            result.add((x, y))
    return result if len(covered) == len(palette) else set()


def verify_partition_syntax(parts):
    """A partial or reordered tuple is a different, unsupported contract."""
    if not parts or any(len(p) != 5 or len(p[2]) != 1 for p in parts):
        raise ValueError("Incomplete partition expression")
    _, output, (term,), _, _ = parts[0]
    if term["kind"] == "group_translation":
        from scripts.v21_group_translation import verify_translation_syntax
        return verify_translation_syntax(parts)
    if (term["kind"] != "relative_partition" or [p[0] for p in parts] != term["palette"]
            or any(new != output or selectors != [term] or total
                   or op != ["copy", -term["dx"], -term["dy"]]
                   for _, new, selectors, op, total in parts)):
        raise ValueError("Inconsistent partition expression")
