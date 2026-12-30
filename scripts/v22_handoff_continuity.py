"""只读核对准备、续接的原始目标及每帧保护。末值恢复不会消掉损坏。

原程序的 holds 适用于准备期。第二步只对明确签发的 protected 计保护信用。
旧票缺 protected 时另外复算外部成员的轨迹，保留声明未知。
"""
from collections import Counter

import numpy as np

from scripts.v22_health import require
from scripts.v22_public_trajectory import guard
from scripts.v22_step_recheck import frame


def address(row):
    return {k:row[k] for k in ("step","command","event","before","action","prefix",
                              "decision","payment","progress","boundary","guard")}


def sites(effect, initial):
    points = effect["members"]
    require(points and all(type(x) is type(y) is int and 0 <= y < len(initial) and
                           0 <= x < len(initial[y]) for x,y in points)
            and len(set(map(tuple,points)))==len(points)
            and type(effect["value"]) is int and 0 <= effect["value"] <= 255
            and type(effect["phase"]) is int and effect["phase"] >= 0, "invalid target")
    return set(map(tuple,points))


def exposure(row, effect, initial, frames):
    points = sites(effect,initial)
    before = frame(initial)
    target = np.zeros(before.shape,dtype=bool)
    for x,y in points:
        target[y,x] = True
    price = address(row)
    if row["boundary"]!="continuous":
        return price
    preceding = before
    edits = 0
    damage = 0
    start = before[target]==effect["value"]
    hits = []
    require(frames, "empty handoff receipt")
    for raw in frames:
        current = frame(raw)
        require(current.shape==before.shape,"resized handoff")
        edits += int(np.count_nonzero((current!=preceding)&~target))
        damage += int(np.count_nonzero((preceding[target]==effect["value"])&(current[target]!=effect["value"])))
        hits.append(int(np.count_nonzero(current[target]==effect["value"])))
        preceding = current
    phase = effect["phase"] or len(frames)
    return dict(price,initial=int(start.sum()),hits=hits,final=hits[-1],
                phase_hits=hits[phase-1] if phase<=len(frames) else None,
                lost=int(np.count_nonzero(start&(preceding[target]!=effect["value"]))),
                losses_in_frames=damage,outside_edits=edits,
                outside_final=int(np.count_nonzero((preceding!=before)&~target)))


class Pairs:
    """每笔准备至多消费紧接的一笔。第二次准备不延长上一次的有效期。"""

    def __init__(self, attempt):
        self.attempt = attempt
        self.rows = []
        self.live = None

    def expire(self, reason, row=None):
        if self.live is not None:
            self.rows[-1].update(status=reason,expiry=address(row) if row else None)
            self.live = None

    def consume(self, row, route, prior, frames):
        paid = route["offer"] if route and route["served"] else None
        kind = paid["kind"] if paid else None
        if kind!="continue":
            self.expire("expired" if row["boundary"]=="continuous" else "boundary",row)
        if kind not in ("prepare","continue"):
            return
        require(paid["command"]==row["action"] and
                guard(route,row["boundary"],frames)==row["guard"], "different charged route")
        if kind=="continue":
            self.close(row,paid,prior,frames)
            return
        plan,effect = paid["plan"],paid["effect"]
        require(paid["opened"] is None and plan["wanted"],"invalid preparation")
        part = exposure(row,effect,prior,frames)
        entry = dict(attempt=self.attempt,first=part,second=None,expiry=None,proof=paid["proof"],
                     program=effect["id"],members=len(effect["members"]),target=effect["value"],
                     phase=effect["phase"],caller=plan["caller"],external=None,new_group=None,
                     protected_new_group=None,restores_original=None,group_after=None,target_change=None)
        self.rows.append(entry)
        if row["boundary"]!="continuous":
            entry.update(status="boundary")
        elif row["guard"]["status"]=="violated":
            entry.update(status="damaged")
        elif not all(0<=y<len(prior) and 0<=x<len(prior[y]) and frames[-1][y][x]==v
                     for x,y,v in plan["wanted"]):
            entry.update(status="refuted")
        else:
            entry.update(status="ready")
            self.live = paid,frames[-1]

    def close(self,row,paid,prior,frames):
        require(self.live is not None, "continuation without ready preparation")
        old,end = self.live
        entry = self.rows[-1]
        first = entry["first"]
        plan,effect = paid["plan"],paid["effect"]
        require(row["step"]==first["step"]+1 and row["before"]==paid["opened"]==first["event"]
                and old["plan"]==plan and plan["caller"]==row["action"]
                and all(old["effect"][k]==effect[k] for k in ("id","members","value","prior","phase"))
                and np.array_equal(prior,end), "changed continuation, source or expiry")
        self.live = None
        second = exposure(row,effect,prior,frames)
        entry.update(second=second,continuation=paid["proof"])
        if row["boundary"]!="continuous":
            entry.update(status="boundary")
            return
        points = sites(effect,prior)
        external = [v for v in plan["holds"] if tuple(v[:2]) not in points]
        declared = plan.get("protected")
        require(declared is None or declared==external, "altered external holds")
        issue = dict(served=True,offer=dict(kind="continue",plan=dict(protected=external)))
        protection = guard(issue,row["boundary"],frames)
        n = entry["members"]
        new = first["initial"]<n and second["final"]==n
        checked = bool(first["payment"] and row["payment"])
        phases = second["phase_hits"]
        damaged = protection["status"]=="violated"
        eligible = checked and declared is not None and bool(external) and phases is not None
        entry.update(external=protection,declared=declared is not None,both_checked=checked,
                     target_change=second["final"]-first["initial"],
                     group_after=second["final"]==n,new_group=new,
                     lost_group=first["initial"]==n and second["final"]<n,
                     restores_original=first["initial"]==n and first["final"]<n and second["final"]==n,
                     protected_new_group=(new and phases==n and not damaged) if eligible else None,
                     status="damaged" if damaged else "completed" if phases==n else
                            "missing_phase" if phases is None else "refuted")

    def finish(self):
        self.expire("tail")
        return self.rows


def totals(rows):
    counts = Counter(preparations=len(rows))
    for r in rows:
        counts[r["status"]] += 1
        counts["continuations"] += int(r["second"] is not None)
        counts["actions"] += 1+int(r["second"] is not None)
        for part in (r["first"],r["second"]):
            if not part:
                continue
            counts["missing_payment"] += int(not part["payment"])
            counts["progress"] += part["progress"][1]-part["progress"][0]
            if "hits" in part:
                counts.update({k:part[k] for k in ("lost","losses_in_frames","outside_edits","outside_final")})
        if r["group_after"] is None:
            counts["no_comparable_pair"] += 1
            continue
        counts["comparable_pairs"] += 1
        counts["originally_complete"] += int(r["first"]["initial"]==r["members"])
        counts["no_declaration"] += int(not r["declared"])
        counts["empty_external"] += int(r["external"]["status"]=="empty")
        counts["external_damaged"] += int(r["external"]["status"]=="violated")
        counts["external_restored"] += r["external"].get("restored",0)
        counts["protected_eligible"] += int(r["protected_new_group"] is not None)
        counts["net_members"] += r["target_change"]
        for k in ("both_checked","new_group","lost_group","restores_original","group_after","protected_new_group"):
            counts[k] += int(r[k] is True)
    return counts
