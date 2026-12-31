"""Check finite membership against a graph of the original generating pairs."""
from collections import deque


def solve(width, pairs, excluded):
    if (type(width) is not int or width < 1 or not isinstance(pairs, (list, tuple))
            or not isinstance(excluded, (list, tuple))):
        raise ValueError("invalid membership domain")

    def label(i):
        if type(i) is not int or not 1 <= i <= width:
            raise ValueError("invalid membership label")
        return i

    graph = [[] for _ in range(width + 1)]

    def component(start):
        seen, queue = {start}, deque([start])
        while queue:
            for j in graph[queue.popleft()]:
                if j not in seen:
                    seen.add(j)
                    queue.append(j)
        return seen

    forest = []
    for row, pair in enumerate(pairs, 1):
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("invalid generating pair")
        i, j = map(label, pair)
        if i == j or j in component(i):
            continue
        graph[i].append(j)
        graph[j].append(i)
        forest.append(row)
    projection = [0] * width
    count = 0
    for i in range(1, width + 1):
        if projection[i - 1]:
            continue
        count += 1
        for j in component(i):
            projection[j - 1] = count
    removed = {}
    for i in excluded:
        removed.setdefault(projection[label(i) - 1], i)
    return dict(projection=projection, forest=forest, allowed=[i for i in range(1, count + 1) if i not in removed],
                blocked=[(i, removed[i]) for i in sorted(removed)])
