"""Conservative four-way junction checks for new designs. No EDA writes."""
from collections import defaultdict
from copy import deepcopy


def graph(group):
    adjacent = defaultdict(list)
    for i, (x, y, u, v) in enumerate(group):
        adjacent[x, y].append((i, (u, v)))
        adjacent[u, v].append((i, (x, y)))
    return adjacent


def junctions(layout):
    for i, group in enumerate(layout["wires"]):
        for (x, y), edges in graph(group).items():
            directions = {((u > x)-(u < x), (v > y)-(v < y)) for _, (u, v) in edges}
            if directions == {(0, 1), (0, -1), (1, 0), (-1, 0)}:
                yield i, (x, y)


def box(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])


def meets(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def obstacles(layout):
    for c in layout["components"]:
        points = [(p["x"], p["y"]) for p in [c, *c["pins"]]]
        xs, ys = zip(*points)
        yield min(xs)-5, min(ys)-5, max(xs)+5, max(ys)+5
        for a in c.get("attributes", []):
            yield box((a["x"], a["y"]), (a["x"], a["y"]))
    for p in layout["terminals"] + layout["texts"]:
        yield box((p["x"], p["y"]), (p["x"], p["y"]))
        if p.get("nameAt"):
            x,y,align=p["nameAt"]
            width=sum(9 if ord(c)>127 else 5 for c in p["net"])
            left=x if align==2 else x-width if align==8 else x-width/2
            yield left,y-8,left+width,y+8
    for at in layout["labelAt"]:
        if at:
            yield box(at, at)


def alternatives(layout, index, center):
    # Slide a simple elbow toward its next vertex. Only shorten the returning
    # segment. No pins, junctions, other traces or labels may be swept across.
    group = layout["wires"][index]
    links = graph(group)
    if len(links[center]) != 4:
        return
    for leg, corner in links[center]:
        if len(links[corner]) != 2:
            continue
        bend, end = next(e for e in links[corner] if e[0] != leg)
        axis = 0 if corner[0] == center[0] else 1
        delta = end[axis] - corner[axis]
        if not delta:
            continue
        trunk, neighbor = next(e for e in links[center] if (e[1][axis]-center[axis])*delta > 0)
        room = min(abs(delta), abs(neighbor[axis]-center[axis]))
        for shift in (25, 20, 15, 10):
            if room-shift < 10:
                continue
            new, turn = list(center), list(corner)
            new[axis] += shift if delta > 0 else -shift
            turn[axis] = new[axis]
            swept = box(center, turn)
            if any(meets(swept, rect) for rect in obstacles(layout)):
                continue
            blocked = False
            for gi, wires in enumerate(layout["wires"]):
                for si, seg in enumerate(wires):
                    if gi == index and (si == bend or si in {j for j, _ in links[center]}):
                        continue
                    if meets(swept, box(seg[:2], seg[2:])):
                        blocked = True
                        break
                if blocked:
                    break
            if blocked:
                continue
            paths = []
            for j, seg in enumerate(group):
                a, b = seg[:2], seg[2:]
                if j == leg:
                    paths.append([new, turn])
                elif j == bend:
                    paths.append([turn, list(end)])
                elif j == trunk:
                    paths.append([a, new, b])
                else:
                    paths.append([a, b])
            yield paths, new


def compile_routes(plan, drawing, enabled=False):
    import batch_plan
    job = batch_plan.prepare(plan, drawing)
    changes = []
    if enabled:
        for i, point in list(junctions(job["layout"])):
            route = i - len(drawing.get("leads", {}))
            if not 0 <= route < len(drawing["routes"]):
                continue
            for paths, new in alternatives(job["layout"], i, point):
                candidate = deepcopy(drawing)
                candidate["routes"][route]["paths"] = paths
                try:
                    checked = batch_plan.prepare(plan, candidate)
                except ValueError:
                    continue
                old, updated = job["layout"], checked["layout"]
                if (set(junctions(updated)) != set(junctions(old)) - {(i, point)}
                        or any(updated[k] != v for k, v in old.items() if k != "wires")):
                    continue
                job, drawing = checked, candidate
                changes.append(dict(group=i, original=list(point), added=new))
                break
    return job, drawing, changes
