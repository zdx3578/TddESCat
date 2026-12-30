"""从已验的同一次公开轨迹计价。只比较原消费者与同一事前可用的直接读法。

latest 使用上一笔同完整命令的绝对帧列。same_start 加上相同的整幅输入。
latest_edits 在当前输入上按原顺序执行上次同令的单格编辑，遇到旧值不符即拒绝。
unchanged 明确承诺一帧、原值不变。参照都不读取本次帧数来改变承诺。
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT/"scripts"), str(ROOT/"python/src")]

import numpy as np

from scripts.v21_capture_identity import verifier_identity
from scripts.v22_chain_review import read, write
from scripts.v22_forks import timeline
from scripts.v22_growth_report import interval, score
from scripts.v22_health import identity, require
from scripts.v22_handoff_continuity import Pairs, totals as count_pairs
from scripts.v22_step_recheck import DUE, frame, population

PEERS = ("unchanged","latest","same_start","latest_edits")
SUBSETS = ("all","restored","multi_position_endpoint","unchanged")
QUESTIONS = ("endpoint","ordered")


class Reference:
    def __init__(self):
        self.latest, self.by_input, self.edits = {}, {}, {}

    def apply(self, cmd, screen):
        if cmd not in self.edits or screen is None:
            return None
        event,program = self.edits[cmd]
        current = frame(screen).copy()
        predicted = []
        for sites,old,new in program:
            if not np.array_equal(current[sites],old):
                return None
            current[sites] = new
            predicted.append(identity(current.tolist()))
        return dict(source=event,images=tuple(predicted))

    def issue(self, cmd, start, screen=None):
        return dict(unchanged=dict(source=None,images=(start,)), latest=self.latest.get(cmd),
                    same_start=self.by_input.get((cmd,start)), latest_edits=self.apply(cmd,screen))

    def close(self, cmd, start, event, images, screen=None, observed=None):
        self.edits.pop(cmd,None)
        if observed is not None:
            require(observed and len(images)==len(observed), "truncated reference")
            before, program = frame(screen), []
            for matrix in observed:
                after = frame(matrix)
                require(after.shape==before.shape, "changed motion basis")
                sites = np.nonzero(before!=after)
                program.append((sites,before[sites],after[sites]))
                before = after
            self.edits[cmd] = event,program
        # 覆写引用，不改动前一次已经签发的对象。
        self.latest[cmd] = self.by_input[cmd,start] = dict(source=event,images=images)

    def clear(self):
        self.latest.clear()
        self.by_input.clear()
        self.edits.clear()


def split(row, peers, images):
    if row["boundary"] != "continuous":
        return None
    require(images and set(peers)==set(PEERS) and all(row[k] in DUE for k in QUESTIONS),
            "missing agreed real outcome")
    sets = ["all"]
    if row["restored"]:
        sets.append("restored")
    if row["sites"]["actual"]>1:
        sets.append("multi_position_endpoint")
    if row["transitions"]==0:
        sets.append("unchanged")
    def check(old):
        if old is None:
            return dict(source=None, endpoint="unknown", ordered="unknown")
        expected = old["images"]
        require(expected and old["source"]!=row["event"],"self-confirmation")
        return dict(source=old["source"], length=len(expected),
                    endpoint="fulfilled" if expected[-1]==images[-1] else "violated",
                    ordered="fulfilled" if expected==images else "violated")
    return dict(step=row["step"],event=row["event"],action=row["action"],sets=sets,
                endpoint=row["endpoint"], ordered=row["ordered"],
                references={k:check(v) for k,v in peers.items()})


def panel(rows, question, peer):
    now = [r[question] for r in rows]
    old = [r["references"][peer][question] for r in rows]
    keys = (("both_right","improved","added_correct"),
            ("regressed","both_wrong","added_wrong"),
            ("lost_correct","lost_wrong","both_missing"))
    def code(x):
        require(x in DUE,"unexpected non-comparable step")
        return 0 if x=="fulfilled" else 1 if x=="violated" else 2
    c = Counter(peer+"_"+keys[code(a)][code(b)] for a,b in zip(now,old,strict=True))
    result = score(dict(c,single_answer=len(rows)),peer)
    require(result["net"]==now.count("fulfilled")-old.count("fulfilled"), "lost joint comparison")
    return dict(result,current=population(now),reference=population(old))


def panels(rows):
    return {s:{q:{p:panel([r for r in rows if s in r["sets"]],q,p) for p in PEERS}
               for q in QUESTIONS} for s in SUBSETS}


def history(data, handoffs=None):
    public = Path(data["public"])
    ref = Reference()
    previous = None
    pairs = Pairs(data["original"]["attempt"]) if handoffs is not None else None
    rows = iter(data["steps"])
    result = []
    for item in timeline(public,data["game"]):
        cmd = item["action"]
        if cmd[0] == 0:
            ref.clear()
            if pairs is not None:
                pairs.expire("boundary")
        else:
            row = next(rows,None)
            require(previous is not None and row is not None and row["before"]==previous["event"]
                    and row["action"]==list(cmd) and
                    all(row[k]==item[k] for k in ("prefix","decision","event","command","step")),
                    "changed physical prefix")
            screen = previous["response"]["frame"][-1]
            start = identity(screen)
            peers = ref.issue(cmd,start,screen)
            # 只在签发之后取本次结果。不让终局、撤销或关卡边界产生成功。
            images = tuple(map(identity,item["response"]["frame"]))
            _,receipt = read(public,"events/"+row["event"]+".json")
            require(receipt["response_blob"]==row["response"]
                    and receipt["request_sha256"]==row["request"],"different receipt")
            if pairs is not None:
                route = None
                if row["guard"].get("leg"):
                    _,decision = read(public,"decisions/"+row["command"]+".json",row["decision"])
                    route = decision["generated_route"]
                    require(route["served"] and route["offer"]["kind"]==row["guard"]["leg"] and
                            route["before"]==row["before"] and route["selected"]==row["action"],
                            "mismatched handoff decision")
                pairs.consume(row,route,screen,item["response"]["frame"])
            record = split(row,peers,images)
            if record is None:
                ref.clear()
            else:
                result.append(record)
                ref.close(cmd,start,item["event"],images,screen,item["response"]["frame"])
        previous = item
    require(next(rows,None) is None and len(result)==data["physical"]["whole"]["continuous"],
            "different history denominators")
    if pairs is not None:
        episodes = pairs.finish()
        require(sum(1+int(x["second"] is not None) for x in episodes)==
                sum(int(bool(row["guard"].get("leg"))) for row in data["steps"]),
                "missing handoff leg")
        handoffs.extend(episodes)
    return result


def compare(folder, seal, output):
    folder,output = folder.resolve(strict=True),output.resolve()
    verifier = verifier_identity()
    require(not verifier["dirty"] and not output.exists() and not output.is_relative_to(folder)
            and not output.is_relative_to(ROOT),"unfrozen reader or reused output")
    _,review = read(folder,"trajectory.json",seal)
    require(review["status"]=="reviewed" and not output.is_relative_to(Path(review["source"])),
            "incomplete review or overlapping output")
    output.mkdir(parents=True)
    games,files,observed,handoffs = {},{},[],{}
    for case in review["cases"]:
        game = case["game"]
        require(not case["failure"] and game not in games and Path(game).name==game and game not in ("..","."),
                "unverified game")
        group = []
        handoffs[game] = []
        for item in case["attempts"]:
            if item["status"]=="no_history":
                continue
            name = game+"-"+item["attempt"]+".json"
            require(Path(name).name==name,"unexpected game path")
            require(name==item["file"] and item["attempt"] in ("initial","transport-retry"), "changed attempt")
            _,report = read(folder,name,item["sha256"])
            require(report["game"]==game and report["producer"]==review["build"]
                    and report["public"]==str(Path(review["source"])/"captures"/game/game/
                    ("" if item["attempt"]=="initial" else item["attempt"])/"public"),"crossed dispatch")
            group.extend(history(report,handoffs[game]))
        games[game] = panels(group)
        observed.extend(group)
        files[game] = write(output,game+".json",group)
    require(review["physical"]["whole"]["continuous"]==len(observed) and verifier_identity()==verifier,
            "incomplete read or changed reader")
    effects = {s:{q:{p:interval({g:v[s][q][p]["difference"] for g,v in games.items()})
                     for p in PEERS} for q in QUESTIONS} for s in SUBSETS}
    pairs = [pair for rows in handoffs.values() for pair in rows]
    audit = dict(source=seal,producer=review["build"],reader=verifier,episodes=handoffs,
                 per_game={g:count_pairs(rows) for g,rows in handoffs.items()},
                 totals=count_pairs(pairs),unit="served_preparation",causal_contribution=None,
                 control_authority=False,formal_acceptance=False)
    detail = dict(source=seal,producer=review["build"],reader=verifier,cases=games,files=files,
                  handoffs=write(output,"handoffs.json",audit),handoff_counts=audit["totals"],
                  totals=panels(observed),games=effects,
                  unit="observed_paid_action",causal_contribution=None,formal_acceptance=False)
    print(write(output,"whole.json",detail),len(games),len(observed))


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("folder",type=Path)
    args.add_argument("output",type=Path)
    args.add_argument("--sha256",required=True)
    opts = args.parse_args()
    compare(opts.folder,opts.sha256,opts.output)
