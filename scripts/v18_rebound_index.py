"""Replay the live role writes and the historical omission index before each V4 dispatch."""
from collections import defaultdict
from dataclasses import dataclass

from tests.bench.v14_computation_process import action_key, response_context
from tests.bench.v14_numeric_process import components, digest, shape


def spans(before, after, covered):
    """Maximal horizontal runs of one public change outside the writer footprint."""
    result = []
    for y,(left,right) in enumerate(zip(before,after,strict=True)):
        for x,(a,b) in enumerate(zip(left,right,strict=True)):
            if a == b or (x,y) in covered:
                continue
            if result and result[-1][0] == y and result[-1][2:] == [x-1,a,b]:
                result[-1][2] = x
            else:
                result.append([y,x,x,a,b])
    return result


def footprint(shapes):
    return {(x+dx,y+dy) for cells in shapes for x,y,_ in cells
            for dx,dy in ((0,0),(0,1),(0,-1),(1,0),(-1,0))}


def compatible_groups(groups, inputs, selected):
    if not all(group in groups for group in inputs):
        return False
    if selected is None:
        return True
    return (selected in groups and sum(len(cells) == len(selected[1]) and shape(color,cells) == shape(*selected)
                                       for color,cells in groups) == 1)


def group_key(cells):
    if not cells or any(c != cells[0][2] for _,_,c in cells):
        return None
    return cells[0][2], frozenset((x,y) for x,y,_ in cells)


def complete_ports(parts, final_groups, residual):
    """For an unambiguous endpoint keep all complete outputs, in producer order."""
    blocked = set(map(tuple,residual))
    for port,part in enumerate(parts,1):
        if part["family"] not in ("translation","pigment") or group_key(part["after"]) not in final_groups:
            continue
        required = {(x,y) for x,y,_ in part["before"]+part["after"]} | set(map(tuple,part["changed"]))
        if required.isdisjoint(blocked):
            yield port


def removed_roles(roles, frames, dimensions, ended, *, final=None):
    """The first missing phase revokes a writer even if an identical role returns."""
    live = set(roles)
    for index,frame in enumerate(frames,1):
        if not live:
            break
        same = (len(frame),len(frame[0])) == dimensions
        valid = set()
        if same and not ended:
            valid = final if index == len(frames) and final is not None else set(components(frame))
        status = "scope_ended" if ended else "unknown" if not same or index < len(frames) else "destroyed"
        for group in live - valid:
            yield group,index,status
        live &= valid


def scope_of(scopes, *contexts):
    choices = [scopes.get(c, {}) for c in contexts]
    return max(s.get("width",1) for s in choices), any(s.get("receipts",False) for s in choices)


@dataclass(frozen=True)
class Step:
    before: str
    event: str
    previous: int
    action: tuple
    context: str
    menu: tuple
    failed: bool
    rebound: bool


class ReboundIndex:
    """Use one-based ordinary command positions, including all earlier attempts.

    Live roles are invalidated or replaced at settlement. Historical trials
    survive loss of a role, but cannot be dispatched across a reset or level.
    """
    def __init__(self, *, all_levels=False):
        self.all_levels = all_levels
        self.rows = [None]
        self.visits = defaultdict(list)
        self.pending = {}
        self.omission_proofs = {}
        self.closed_omission = None
        self.active = defaultdict(dict)
        self.roles = {}
        self.receipts = {}
        self.boundaries = {}
        self.previous = 0

    def _suffix(self, pos, scope, receipt):
        from tests.bench.v14_program_process import public_receipt
        width, include = scope
        values, refs = [], []
        while pos and len(values) < width:
            row = self.rows[pos]
            if include and pos not in self.receipts:
                self.receipts[pos] = public_receipt(receipt(row.event)[1])
            values.append((row.action,self.receipts[pos]) if include else row.action)
            refs.append(row.event)
            pos = row.previous
        return values[::-1],refs[::-1]

    def _blocked(self, context, action, previous, scopes, receipt, *, failures=False):
        scope = scope_of(scopes,context)
        expected = self._suffix(previous,scope,receipt)[0]
        for i in self.visits.get((context,action),()):
            row = self.rows[i]
            if not (row.failed if failures else not row.rebound):
                continue
            if (not failures and scope == (1,False)) or self._suffix(row.previous,scope,receipt)[0] == expected:
                return True
        return False

    def _offer(self, prior, context, scopes, receipt):
        if not self.previous or (not self.all_levels and prior["levels_completed"]) or prior["state"] != "NOT_FINISHED":
            return None
        last = self.rows[self.previous]
        records = self.active.get((tuple(sorted(prior["available_actions"])),last.action))
        if not records:
            return None
        frame = prior["frame"][-1]
        groups = set(components(frame))
        best = order = None
        for (source,action), record in records.items():
            trial, inputs, selected, protected = record
            if source == context or not compatible_groups(groups,inputs,selected):
                continue
            writer, consumer = self.rows[trial["writer"]], self.rows[trial["consumer"]]
            scope = scope_of(scopes,source,context)
            old, left = self._suffix(writer.previous,scope,receipt)
            live, right = self._suffix(self.previous,scope,receipt)
            if (len(old) != scope[0] or old != live
                    or self._blocked(source,action,writer.previous,scopes,receipt,failures=True)
                    or self._blocked(context,action,self.previous,scopes,receipt,failures=True)
                    or any(self._suffix(self.rows[i].previous,scope,receipt)[0] == live
                           for i in self.visits.get((context,action),()))):
                continue
            reference = receipt(writer.before)[1]["frame"][-1]
            if (len(reference) != len(frame) or len(reference[0]) != len(frame[0])
                    or any(reference[y][x] != frame[y][x] for x,y in protected
                           if 0 <= y < len(frame) and 0 <= x < len(frame[0]))):
                continue
            changes = spans(reference,frame,protected)
            if not changes:
                continue
            rank = (sum(b-a+1 for _,a,b,_,_ in changes),len(trial["candidates"]),
                    trial["consumer"],trial["writer"],trial["output_port"],action)
            if order is not None and rank >= order:
                continue
            refs = [trial["writer"],trial["consumer"],*(c["writer"] for c in trial["candidates"])]
            reads = [r for i in refs for r in (self.rows[i].before,self.rows[i].event)]
            uncontrolled = dict(pixel_spans=changes,available_added=[],available_removed=[],
                                observed_before=writer.before,prepared_before=last.event)
            obligation = dict(trial, comparison_context=context, source_context=source,source_event=writer.before,
                              writer_event=writer.event,consumer_event=consumer.event,consumer_before=consumer.before,
                              reads=list(dict.fromkeys(reads+left+right+[last.event])), paired_scope="confounded_rebinding",
                              uncontrolled=uncontrolled,isolated=False,before=last.event,
                              history_width=scope[0],history_receipts=scope[1])
            command = dict(id=action[0],x=action[1],y=action[2]) if action[0] == 6 else dict(id=action[0])
            best = dict(source="relation",reason="test_rebound_omission",action=command,
                        subject=["test_rebound_omission",list(action),[],[],obligation])
            order = rank
        return best

    def _open(self, row, prior, scopes, receipt):
        frame = prior["frame"][-1]
        selected = None
        if row.action[0] == 6:
            selected = next((g for g in components(frame) if row.action[1:] in g[1]),None)
            if selected is None:
                return []
        roles = sorted((r for r in self.roles.values() if r[1]),key=lambda r:(r[0]["writer"],r[0]["output_port"]))
        opened = []
        for fact,_,_ in roles:
            writer = self.rows[fact["writer"]]
            source = writer.context
            address = (source,row.action)
            if (source == row.context or row.action[0] not in writer.menu or address in self.pending
                    or self._blocked(source,row.action,writer.previous,scopes,receipt)):
                continue
            reference = receipt(writer.before)[1]["frame"][-1]
            if (len(reference) != len(frame) or len(reference[0]) != len(frame[0])
                    or selected is not None and selected not in components(reference)):
                continue
            matched = [(f,patch,part) for f,patch,part in roles
                       if all(reference[y][x] == a and frame[y][x] == b for x,y,a,b in patch)]
            candidates = [f for f,_,_ in matched]
            if fact not in candidates:
                continue
            covered = {(x,y) for _,patch,_ in matched for x,y,_,_ in patch}
            added,removed = sorted(set(row.menu)-set(writer.menu)), sorted(set(writer.menu)-set(row.menu))
            outside = spans(reference,frame,covered)
            controls = dict(observed_before=writer.before,prepared_before=row.before,
                            available_added=added,available_removed=removed)
            command = dict(id=row.action[0],x=row.action[1],y=row.action[2]) if selected else dict(id=row.action[0])
            opened.append(dict(context=source,action=command,candidates=candidates,**controls,
                               isolated=len(matched)==1 and not outside and not added and not removed,
                               uncontrolled_pixels=sum(b-a+1 for _,a,b,_,_ in outside)))
            self.pending[address] = fact["writer"]
            # Seal the opening while all writers are still available.
            # Ordinary contrasts also survive a reset of the live role set.
            trial = dict(fact, consumer=len(self.rows)-1, comparison_context=source, candidates=candidates,
                         uncontrolled=dict(controls, pixel_spans=outside), isolated=opened[-1]["isolated"])
            self.omission_proofs[address] = (trial["consumer"], digest(trial))
            if not writer.previous or added or removed:
                continue
            shapes = [part[k] for _,_,part in matched for k in ("before","after")]
            if not all(shapes):
                continue
            if selected:
                shapes.append([(x,y,selected[0]) for x,y in selected[1]])
            trial = dict(fact,consumer=len(self.rows)-1,candidates=candidates,
                         source_uncontrolled=dict(controls,pixel_spans=outside))
            bucket = (writer.menu,self.rows[writer.previous].action)
            inputs = [group_key(part["before"]) for _,_,part in matched]
            self.active[bucket][address] = (trial,inputs,selected,footprint(shapes))
        return opened

    def _close(self, row, scopes, receipt):
        address = row.context,row.action
        if row.rebound or address not in self.pending:
            return
        writer = self.rows[self.pending[address]]
        scope = scope_of(scopes,row.context)
        if (scope != (1,False)
                and self._suffix(row.previous,scope,receipt)[0] != self._suffix(writer.previous,scope,receipt)[0]):
            return
        del self.pending[address]
        proof = self.omission_proofs.pop(address, None)
        if proof is not None:
            self.closed_omission = (row, *proof)
        if writer.previous:
            bucket = writer.menu,self.rows[writer.previous].action
            self.active.get(bucket,{}).pop(address,None)
            if bucket in self.active and not self.active[bucket]:
                del self.active[bucket]

    def _update_roles(self, relation, evidence, prior, response, ended):
        flow, effects = relation["fact_flow"],evidence["effects"]
        before, after = prior["frame"][-1], response["frame"][-1]
        writes = [entry for entry in flow["established"] if entry["kind"] == "role_support"]
        wanted = writes or any(p["family"] in ("translation","pigment") for p in effects)
        groups = set(components(after)) if wanted and not ended else None
        removed = []
        for group,index,status in removed_roles(self.roles,response["frame"],(len(before),len(before[0])),ended,
                                                final=groups):
            fact,_,_ = self.roles.pop(group)
            removed.append((self.rows[fact["writer"]].event,fact["output_port"],index,status))
        lost = [(f["writer_event"],f["output_port"],f["frame"],f["status"]) for f in flow["invalidated"]
                if f["kind"] == "role_support"]
        if sorted(lost) != sorted(removed):
            raise ValueError("Omission role invalidation differs from the actual public phases")
        if ended or {"object_boundary","levels_completed"}.intersection(evidence["public_delta"]):
            if writes:
                raise ValueError("Omission role write crossed a scene boundary")
            return
        if not wanted:
            return
        possible = list(complete_ports(effects,groups,evidence["residual"]))
        ports = [f["output_port"] for f in writes]
        # Partial interpretations require additional evidence. Never invent
        # their writes merely because a matching group is visible.
        if ports != (possible if evidence["complete"] else [i for i in possible if i in ports]):
            raise ValueError("Omission index lost a complete role or used an unobserved output")
        producer = relation["producer"]
        for entry in writes:
            port = entry["output_port"]
            if (type(entry["writer"]) is not int or entry["writer"] != len(self.rows)-1
                    or entry["writer_event"] != self.rows[-1].event
                    or type(port) is not int or not 1 <= port <= len(effects)):
                raise ValueError("An omission fact lacks its actual writer")
            part = effects[port-1]
            cells = {(x,y) for x,y,_ in part["before"]+part["after"]}
            if not all(0 <= y < len(before) and 0 <= x < len(before[y]) for x,y in cells):
                raise ValueError("Omission patch crossed the public frame extent")
            changes = sorted((x,y) for x,y in cells if before[y][x] != after[y][x])
            expected_relation = (producer["relations"][port-1] if producer else
                                 part["family"]+"-"+digest([shape(*group_key(part["before"])),part["values"]]))
            if (changes != list(map(tuple,part["changed"])) or
                    any(before[y][x] != v for x,y,v in part["before"]) or
                    entry["producer"] != (producer["key"] if producer else None) or
                    entry["relation"] != expected_relation):
                raise ValueError("Omission input lost its original public patch or producer")
            patch = [(x,y,before[y][x],after[y][x]) for x,y in changes]
            fact = {k:entry[k] for k in ("writer","output_port","producer","relation")}
            self.roles[group_key(part["after"])] = fact,patch,part

    def consume(self, event, prior, response, decision, check, scopes, access, check_at, *, raw):
        """Derive the winner before indexing this receipt, including on raw dispatches."""
        self.closed_omission = None
        receipt = access["receipt"]
        if self.previous and self.rows[self.previous].event != event["before_ref"]:
            if receipt(event["before_ref"])[0]["action"]["id"] != 0:
                raise ValueError("Omission index skipped an ordinary public action")
            self.previous = 0
            self.roles.clear()
            self.active.clear()
        origin = response_context(prior)
        expected = self._offer(prior,origin,scopes,receipt)
        if self.all_levels or not prior["levels_completed"]:
            actual = [{k:p[k] for k in ("source","reason","action","subject")}
                      for p in decision["task_arbitration"]["candidates"]
                      if p["source"] == "relation" and p["reason"] == "test_rebound_omission"]
            if digest(actual) != digest([] if raw or expected is None else [expected]):
                raise ValueError("The public prefix disagrees with its indexed rebound omission")
        relation = check["public_relation_feedback"]
        split = decision.get("coverage_predecessor_version") == 1
        parent = 0 if split and event["action"]["id"] == 7 else self.previous
        flow = relation["fact_flow"]
        if (relation["event"] != event["event_id"] or relation["before"] != event["before_ref"]
                or relation["context"] != origin or relation["prior"] !=
                (self.rows[parent].event if parent else None)):
            raise ValueError("Omission history changed an ordinary position or its observed predecessor")
        rebound = (flow["confirmed_task"] or {}).get("intent") == "test_rebound_omission"
        if rebound != ((decision.get("public_relation_task") or {}).get("intent") == "test_rebound_omission"):
            raise ValueError("Omission settlement changed the actual relation task")
        row = Step(event["before_ref"],event["event_id"],parent,tuple(action_key(event["action"])),
                   origin,tuple(sorted(prior["available_actions"])),response["state"]=="GAME_OVER",rebound)
        self.rows.append(row)
        advanced = response["levels_completed"] > prior["levels_completed"]
        ended = advanced or response["state"] != "NOT_FINISHED"
        if self.all_levels or not prior["levels_completed"]:
            visible = (any(prior[k] != response[k] for k in ("levels_completed","state","available_actions"))
                       or any(f != prior["frame"][-1] for f in response["frame"]))
            opened = []
            if not row.failed and not rebound and visible and (advanced or response["state"]=="WIN"
                                                               or relation["producer"] is not None):
                opened = self._open(row,prior,scopes,receipt)
            if digest(opened) != digest(flow["proposed_omissions"]):
                raise ValueError("Omission trial differs from the live public role writes")
            self._close(row,scopes,receipt)
            self._update_roles(relation,check["evidence"],prior,response,ended)
        # The ancestry walk only reads these two fields. Keep its inputs from the
        # original full audit without expanding unrelated verdicts a second time.
        self.boundaries[row.event] = relation["attempt"], "object_boundary" in check["evidence"]["public_delta"]
        self.visits[origin,row.action].append(len(self.rows)-1)
        if ended:
            self.active.clear()
            self.roles.clear()
        if split:
            from scripts.v14_public_prefix import continuous_history
            self.previous = len(self.rows)-1 if continuous_history(event, prior, response) else 0
        else:
            self.previous = 0 if advanced else len(self.rows)-1
        return expected
