"""Lossless concrete edits first. No learned object, historical predictor or game-specific rule."""
from collections import Counter,defaultdict
from dataclasses import dataclass
from hashlib import sha256
from operator import itemgetter
from pathlib import Path
import argparse
import json


def require(value,detail):
    if not value:
        raise ValueError(detail)


def difference(before,after,width):
    return tuple((address%width,address//width,old,new)
                 for address,(old,new) in enumerate(zip(before,after,strict=True)) if old!=new)


def replay(before,edits,width):
    current=bytearray(before)
    for column,row,old,new in edits:
        address=row*width+column
        require(current[address]==old,"unexpected prior value")
        current[address]=new
    return bytes(current)


@dataclass(frozen=True)
class ConcreteChange:
    source: int
    command: tuple
    extent: tuple
    windows: tuple
    endpoint: tuple


def record(number,command,width,height,before,phases):
    require(phases and len(before)==width*height,"missing input")
    latest=before
    windows=[]
    for observed in phases:
        edits=difference(latest,observed,width)
        latest=replay(latest,edits,width)
        require(latest==observed,"adjacent reconstruction")
        windows.append(edits)
    endpoint=difference(before,phases[-1],width)
    require(replay(before,endpoint,width)==phases[-1],"terminal reconstruction")
    return ConcreteChange(number,command,(width,height),tuple(windows),endpoint)


FIELDS=("column","row","before","after")
PROJECTIONS=[itemgetter(*(index for index in range(4) if index!=missing)) for missing in range(4)]


def projections(pattern):
    # Compare multiset projections without assigning a preferred member or a spatial origin.
    for field,project in zip(FIELDS,PROJECTIONS,strict=True):
        yield field,tuple(tuple(sorted(map(project,window))) for window in pattern.windows)


def chain_and_compare(earlier,later):
    # Endpoint continuity and repetition are different questions.
    left={(column,row):(old,new) for column,row,old,new in earlier.endpoint}
    right={(column,row):(old,new) for column,row,old,new in later.endpoint}
    overlap=left.keys()&right.keys()
    require(all(left[point][1]==right[point][0] for point in overlap),"middle value mismatch")
    restored=sum(left[point][0]==right[point][1] for point in overlap)
    if not earlier.endpoint or not later.endpoint:
        return len(overlap),restored,0,[]
    common={}
    for field,project in zip(FIELDS,PROJECTIONS,strict=True):
        first=Counter(map(project,earlier.endpoint))
        second=Counter(map(project,later.endpoint))
        common[field]=sum((first&second).values())
    maximum=max(common.values())
    winners=[field for field,amount in common.items() if maximum and amount==maximum]
    return len(overlap),restored,maximum,winners


def coordinate_matches(earlier,later):
    # An observed displacement of edit rows is not a prediction of future motion.
    best={}
    for axis in (0,1):
        project=PROJECTIONS[axis]
        index=defaultdict(list)
        for row in later.endpoint:
            index[project(row)].append(row[axis])
        counts=Counter(value-row[axis] for row in earlier.endpoint for value in index.get(project(row),()))
        if counts:
            size=max(counts.values())
            best[FIELDS[axis]]=[size,sorted(key for key,count in counts.items() if count==size)]
    return best


def adjacent_parts(earlier,later):
    # Phase ordinal here is one proposed alignment, not a universal object identity.
    shared,earlier_only,later_only=[],[],[]
    for phase in range(max(len(earlier.windows),len(later.windows))):
        first=set(earlier.windows[phase]) if phase<len(earlier.windows) else set()
        second=set(later.windows[phase]) if phase<len(later.windows) else set()
        common=first&second
        shared.append(common)
        earlier_only.append(first-common)
        later_only.append(second-common)
    for source,residual in ((earlier,earlier_only),(later,later_only)):
        for phase,window in enumerate(source.windows):
            require(shared[phase]|residual[phase]==set(window),"incomplete decomposition")
    return tuple(sum(map(len,portion)) for portion in (shared,earlier_only,later_only))


def one_field_pattern(earlier,later,field):
    # Equal rows survive unchanged. For the remaining rows, the retained fields
    # determine matching groups. Ties are paired deterministically for reconstruction only.
    missing=FIELDS.index(field)
    project=PROJECTIONS[missing]
    parameters={}
    constants=[]
    roles=[]
    ambiguous=False
    for phase,(first,second) in enumerate(zip(earlier.windows,later.windows,strict=True)):
        shared=set(first)&set(second)
        constants.extend((phase,row) for row in sorted(shared))
        left,right=defaultdict(list),defaultdict(list)
        for row in set(first)-shared:
            left[project(row)].append(row[missing])
        for row in set(second)-shared:
            right[project(row)].append(row[missing])
        require(left.keys()==right.keys(),"lost retained fields")
        for key in sorted(left):
            ambiguous |= len(left[key])>1
            for pair in zip(sorted(left[key]),sorted(right[key]),strict=True):
                slot=parameters.setdefault(pair,len(parameters))
                roles.append((phase,key,slot))
    bindings=list(parameters)
    for side,source in enumerate((earlier,later)):
        rebuilt=[[] for window in source.windows]
        for phase,row in constants:
            rebuilt[phase].append(row)
        for phase,key,slot in roles:
            full=key[:missing]+(bindings[slot][side],)+key[missing:]
            rebuilt[phase].append(full)
        require(all(sorted(actual)==sorted(proposed) for actual,proposed
                    in zip(source.windows,rebuilt,strict=True)),"source not recoverable")
    return dict(field=field,constant_count=len(constants),changed_count=len(roles),
                parameters=bindings,ambiguous=ambiguous,roles=roles)


class Study:
    def __init__(self):
        self.counts=Counter()
        self.links=[]
        self.examples=[]
        self.details=[]
        self.neighbors=[]
        self.boundary()

    def boundary(self):
        self.previous=None
        self.index={}

    def accept(self,pattern):
        counts=self.counts
        counts["actions"]+=1
        counts["windows"]+=len(pattern.windows)
        counts["edits"]+=sum(map(len,pattern.windows))
        counts["endpoint_edits"]+=len(pattern.endpoint)
        counts["empty_endpoint"]+=int(not pattern.endpoint)
        counts["changed_then_restored"]+=int(not pattern.endpoint and any(pattern.windows))
        counts["empty_windows"]+=sum(not edits for edits in pattern.windows)
        if self.previous is not None:
            counts["adjacent_action_pairs"]+=1
            counts_for_pair=adjacent_parts(self.previous,pattern)
            overlap,restored,shared,fields=chain_and_compare(self.previous,pattern)
            self.neighbors.append([self.previous.source,pattern.source,*counts_for_pair,
                                   overlap,restored,shared,fields])
            counts["pairs_with_chained_cells"]+=int(overlap>0)
            counts["chained_cells"]+=overlap
            counts["restored_cells"]+=restored
            counts["pairs_with_one_field_partial_match"]+=int(shared>0)
            counts["adjacent_with_shared_rows"]+=int(counts_for_pair[0]>0)
            counts["identical_adjacent_edits"]+=int(pattern.windows==self.previous.windows)
        # Only an optional search over already recorded patterns. Dropping a field on
        # the comparison key never deletes its actual values or any original rows.
        if any(pattern.windows):
            for field,projected in projections(pattern):
                key=pattern.command,pattern.extent,field,projected
                prior=self.index.get(key)
                if prior is not None and prior.windows!=pattern.windows:
                    lifted=one_field_pattern(prior,pattern,field)
                    self.links.append([prior.source,pattern.source,field,lifted["constant_count"],
                                       lifted["changed_count"],len(lifted["parameters"]),lifted["ambiguous"]])
                    if not lifted["ambiguous"] and len(lifted["parameters"])==1:
                        self.examples.append(dict(earlier=prior.source,later=pattern.source,**lifted))
                        counts["one_shared_parameter"]+=1
                        counts["adjacent_shared_parameter"]+=int(prior is self.previous)
                    counts["one_field_links"]+=1
                    counts["adjacent_one_field_links"]+=int(prior is self.previous)
                self.index[key]=pattern
        self.previous=pattern


def archive(public,refusal=None):
    # No calls to the old candidate generator or its history. Audit labels only after recording.
    index={entry["path"]:entry for entry in json.loads((public/"artifact-index.json").read_bytes())["files"]}
    def read(path):
        raw=(public/path).read_bytes()
        expected=index["public/"+path]
        require(len(raw)==expected["bytes"] and sha256(raw).hexdigest()==expected["sha256"],path)
        return json.loads(raw)

    labels=defaultdict(dict)
    audit=defaultdict(Counter)
    for path in sorted(refusal.glob("segment-*.jsonl")) if refusal else []:
        for line in path.read_text().splitlines():
            label=json.loads(line)
            require(label["value"] not in labels[label["sequence"]],"duplicate projection")
            labels[label["sequence"]][label["value"]]=label
    study=Study()
    previous=predecessor=None
    recorded={}
    shifts=[]
    for path in sorted(key[7:] for key in index if key.startswith("public/events/")):
        event=read(path)
        require(event["before_ref"]==predecessor and event["completion"]=="confirmed","event chain")
        response=read("blobs/"+event["response_blob"])
        number=event["sequence"]
        require(response["action_input"]["id"]==event["action"]["id"],"command")
        current=response["frame"]
        continuous=(previous is not None and 1<=event["action"]["id"]<=6 and
                    previous["state"]==response["state"]=="NOT_FINISHED" and
                    previous["levels_completed"]==response["levels_completed"] and
                    not response.get("full_reset",False) and
                    all(tuple(map(len,frame))==tuple(map(len,previous["frame"][-1])) for frame in current))
        if continuous:
            initial=previous["frame"][-1]
            width=len(initial[0])
            before=bytes(cell for line in initial for cell in line)
            phases=[bytes(cell for line in frame for cell in line) for frame in current]
            command=tuple(sorted(event["action"].items()))
            pattern=record(number,command,width,len(initial),before,phases)
            if study.previous is not None:
                shifts.append([study.previous.source,number,coordinate_matches(study.previous,pattern)])
            study.accept(pattern)
            recorded[number]=pattern
            study.details.append([number,[len(window) for window in pattern.windows],len(pattern.endpoint)])
            for ink,label in labels.pop(number,{}).items():
                members={address for address,value in enumerate(before) if value==ink}
                require(len(members)==label["before"] and event["action"]["id"]==label["command"],"source")
                for column,row,old,new in pattern.endpoint:
                    address=row*width+column
                    if ink==old:
                        members.remove(address)
                    if ink==new:
                        members.add(address)
                require(members=={address for address,value in enumerate(phases[-1]) if value==ink}
                        and len(members)==label["after"],"projection mismatch")
                audit["first" if number==label["first_refusal"] else "later"][label["observed"]]+=1
                study.counts["verified_old_refusal_projections"]+=1
        else:
            study.boundary()
            study.counts["boundary_or_reset"]+=1
        previous=response
        predecessor=event["event_id"]
    require(not labels,"unreconciled old queries")
    return dict(summary=study.counts,links=study.links,actions=study.details,neighbors=study.neighbors,
                shifts=shifts,examples=study.examples,audit=dict(audit)),recorded


def endpoint_replays(directory):
    # Only the public endpoint decoder is imported. There is no shared history across files.
    from v21_pairwise_effects import episodes
    totals=Counter()
    games={}
    for path in sorted(directory.glob("replay-*.js")):
        study=Study()
        for item in episodes(path):
            if item[0]=="prepare":
                _,number,restart,old,width,height,action=item
                if restart:
                    study.boundary()
                continue
            _,kind,after=item
            if kind!="ordinary":
                study.boundary()
                continue
            study.accept(record(number,action,width,height,old,[after]))
        totals.update(study.counts)
        games[path.stem[7:]]=study.counts
    return dict(summary=totals,games=games)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("public",type=Path)
    parser.add_argument("refusal",type=Path)
    parser.add_argument("replays",type=Path)
    parser.add_argument("report",type=Path)
    options=parser.parse_args()
    native,records=archive(options.public,options.refusal)
    independent,unlabeled_records=archive(options.public)
    require(records==unlabeled_records,"audit labels changed the underlying records")
    for field in ("links","actions","neighbors","shifts","examples"):
        require(native[field]==independent[field],("audit labels changed",field))
    native["unchanged_without_old_labels"]=True
    endpoints=endpoint_replays(options.replays)
    require(len(endpoints["games"])==25 and native["summary"]["verified_old_refusal_projections"]==4369,
            "incomplete evidence for this audit")
    options.report.write_text(json.dumps(dict(archive=native,endpoints=endpoints),sort_keys=True)+"\n")
    print(native["summary"],endpoints["summary"])
