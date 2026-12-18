"""Independent four-connected directional counts in the pre-command frame."""
from collections import defaultdict


def contact_count(frame, cells, shift, ink):
    dx, dy = shift
    if not all(type(v) is int for v in shift) or abs(dx) + abs(dy) != 1:
        raise ValueError("A contact direction must be one four-neighbour step")
    if type(ink) is not int or not 0 <= ink <= 15:
        raise ValueError("Invalid contact pigment")
    entering = {(x + dx, y + dy) for x, y in cells} - set(cells)
    if any(not (0 <= y < len(frame) and 0 <= x < len(frame[y])) for x, y in entering):
        return None
    return sum(frame[y][x] == ink for x, y in entering)


def contact_cuts(rows):
    # Rows are grouped on the exact previously visible role and unordered
    # neighbourhood. Each record still owns its original frame and support.
    groups = defaultdict(list)
    for role, colors, positive, frame, cells in rows:
        if len(colors) > 1:
            groups[role, tuple(sorted(colors))].append((positive, frame, cells))
    for (role, colors), group in groups.items():
        if len({positive for positive, _, _ in group}) < 2:
            continue
        for shift in ((0, 1), (1, 0), (-1, 0), (0, -1)):
            for ink in colors:
                measurements = [(yes, contact_count(frame, cells, shift, ink)) for yes, frame, cells in group]
                readings = {v for _, v in measurements if v is not None}
                if len({yes for yes, v in measurements if v is not None}) < 2:
                    continue
                for cut in sorted(readings)[1:]:
                    yield ("contact_count_at_least", *role, shift, ink, cut)
