"""Find the earliest route supported by a prepared, time-bounded pathway snapshot."""
import argparse
from collections import Counter, defaultdict
from datetime import date
import heapq
import json
from pathlib import Path
import re
import sys

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", re.ASCII)
TIME = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", re.ASCII)
MAX_BYTES = 1024 * 1024


class Invalid(ValueError):
    """The input is unusable."""


def keys(value, names):
    if not isinstance(value, dict) or set(value) != set(names.split()):
        raise Invalid("Unexpected fields")


def code(value):
    if not isinstance(value, str) or ID.fullmatch(value) is None:
        raise Invalid("Invalid identifier")
    return value


def minute(value, end=False):
    if end and value == "24:00":
        return 1440
    if not isinstance(value, str) or TIME.fullmatch(value) is None:
        raise Invalid("Use HH:MM local time")
    return int(value[:2]) * 60 + int(value[3:])


def clock(value):
    return f"{value // 60:02d}:{value % 60:02d}"


def one_day(value):
    if not isinstance(value, str):
        raise Invalid("Invalid date")
    checked = date.fromisoformat(value)
    if checked.isoformat() != value:
        raise Invalid("Use YYYY-MM-DD")
    return value


def unique(items):
    out = {}
    for key, value in items:
        if key in out:
            raise Invalid("Duplicate JSON field")
        out[key] = value
    return out


def no_constant(_):
    raise Invalid("Invalid JSON number")


def load(path):
    if path.is_symlink() or not path.is_file():
        raise Invalid("Expected a regular input file")
    with path.open("rb") as file:
        data = file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise Invalid("Snapshot too large")
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=no_constant)


def graph(packet):
    keys(packet, "schema date nodes edges")
    if packet["schema"] != "detour-window/v1":
        raise Invalid("Unsupported snapshot schema")
    one_day(packet["date"])
    nodes, edges = packet["nodes"], packet["edges"]
    if (not isinstance(nodes, list) or not 2 <= len(nodes) <= 500 or
            not isinstance(edges, list) or len(edges) > 2000):
        raise Invalid("Snapshot exceeds graph limits")
    by_name = {}
    for n in nodes:
        keys(n, "id wait")
        name = code(n["id"])
        if name in by_name or type(n["wait"]) is not bool:
            raise Invalid("Duplicate or invalid node")
        by_name[name] = n["wait"]
    grouped = defaultdict(list)
    known_ids = set()
    for e in edges:
        keys(e, "id from to minutes access shelter status source windows")
        eid, origin, target, source = (code(e[k]) for k in ("id","from","to","source"))
        if eid in known_ids or origin not in by_name or target not in by_name or origin == target:
            raise Invalid("Invalid edge endpoints or duplicate edge")
        known_ids.add(eid)
        if (type(e["minutes"]) is not int or not 1 <= e["minutes"] <= 360 or
                e["access"] not in ("step-free","steps","unknown") or
                e["shelter"] not in ("covered","open","unknown") or
                e["status"] not in ("verified","unknown") or
                not isinstance(e["windows"], list) or len(e["windows"]) > 24):
            raise Invalid("Invalid edge values")
        normalized = []
        for pair in e["windows"]:
            if not isinstance(pair, list) or len(pair) != 2:
                raise Invalid("Invalid availability window")
            start, end = minute(pair[0]), minute(pair[1], end=True)
            if start >= end or (normalized and start < normalized[-1][1]):
                raise Invalid("Overlapping, unordered or empty edge windows")
            # Contiguous verified windows impose no interruption.
            if normalized and start == normalized[-1][1]:
                normalized[-1] = normalized[-1][0], end
            else:
                normalized.append((start,end))
        grouped[origin].append((eid, target, e["minutes"], e["access"], e["shelter"],
                                e["status"], source, normalized))
    for children in grouped.values():
        children.sort()
    return by_name, grouped


def departures(windows, arrival, length, deadline, can_wait, destination_can_wait):
    # Multiple later states matter if the next node forbids waiting: that
    # node may need a later arrival to connect to its next opening.
    for opened, closed in windows:
        if not can_wait:
            if opened <= arrival and arrival + length <= min(closed, deadline):
                yield arrival
                return
            continue
        first = max(opened, arrival)
        last = min(closed, deadline) - length
        if first > last:
            continue
        if destination_can_wait:
            yield first
            return
        yield from range(first,last+1)


def solve(packet, origin, target, as_of, start, deadline, step_free=False, covered=False):
    nodes, edges = graph(packet)
    if one_day(as_of) != packet["date"]:
        return {"status":"snapshot-date-mismatch","route":[]}
    begin, limit = minute(start), minute(deadline, end=True)
    if origin not in nodes or target not in nodes or limit < begin:
        raise Invalid("Unknown endpoints or deadline before start")
    waiting_best = {origin:begin} if nodes[origin] else {}
    seen = {(origin,begin)}
    prev = {}
    queue = [(begin,origin)]
    excluded = Counter()
    expansions = 0
    while queue:
        now, node = heapq.heappop(queue)
        if nodes[node] and waiting_best[node] != now:
            continue
        if node == target:
            route = []
            finish = now
            while (node,now) != (origin,begin):
                last, then, depart, eid, source = prev[node,now]
                route.append({"edge":eid,"from":last,"to":node,"depart":clock(depart),
                              "arrive":clock(now),"wait_minutes":depart-then,"source":source})
                node, now = last, then
            return {"status":"supported","arrival":clock(finish),"route":route[::-1]}
        for eid,end,length,access,shelter,status,source,windows in edges[node]:
            expansions += 1
            if expansions > 250000:
                return {"status":"search-limit","route":[]}
            if status != "verified":
                excluded["unverified"] += 1
                continue
            if step_free and access != "step-free":
                excluded["not_verified_step_free"] += 1
                continue
            if covered and shelter != "covered":
                excluded["not_verified_covered"] += 1
                continue
            for depart in departures(windows, now, length, limit, nodes[node], nodes[end] or end == target):
                arrives = depart + length
                if nodes[end] and arrives >= waiting_best.get(end, 1441):
                    continue
                if (end,arrives) in seen:
                    continue
                if len(seen) >= 50000:
                    return {"status":"search-limit","route":[]}
                if nodes[end]:
                    waiting_best[end] = arrives
                seen.add((end,arrives))
                prev[end,arrives] = (node,now,depart,eid,source)
                heapq.heappush(queue,(arrives,end))
    return {"status":"no-supported-route","route":[],"excluded_edge_checks":dict(sorted(excluded.items()))}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet",type=Path)
    parser.add_argument("--date",required=True)
    parser.add_argument("--from",dest="origin",required=True)
    parser.add_argument("--to",required=True)
    parser.add_argument("--at",required=True)
    parser.add_argument("--by",required=True)
    parser.add_argument("--step-free",action="store_true")
    parser.add_argument("--covered",action="store_true")
    args = parser.parse_args(argv)
    try:
        result=solve(load(args.packet),args.origin,args.to,args.date,args.at,args.by,args.step_free,args.covered)
    except (OSError,ValueError,RecursionError):
        print("Invalid or unreadable pathway snapshot.", file=sys.stderr)
        return 2
    print(json.dumps(result,sort_keys=True,indent=2))
    return 0 if result["status"] == "supported" else 1


if __name__ == "__main__":
    sys.exit(main())
