"""Recompute scoped relation, program and construction claims on original SDK receipts."""
from collections import Counter, defaultdict
from functools import lru_cache
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
import re
import struct
from pathlib import Path

from scripts.v14_public_prefix import read_public_decision_and_prediction, read_public_file
from scripts.check_v13_process import check_command_binding, public_response
from scripts.v14_public_validation import (
    checked_program_interface_confirmation, checked_query_contracts, checked_question_outcomes,
    minimal_distinction_cover, semantic_digest,
)
from tests.bench.v14_numeric_process import checked_endpoint_windows
from tests.bench.check_real_public import (
    frozen_history_priority, frozen_offer_ranking, offer_merit, planning_service, prospective_history_offer,
)


M1_IDS = tuple(f"P{i:02}" for i in range(9, 25)) + tuple(f"I{i:02}" for i in range(1, 8)) + ("I15",)
M2_IDS = ("P25", "P33", "P34", "P36", "I11", "I12", "I14", "abstract_control", "public_program_revision")

# Each named requirement needs affirmative evidence. An unobserved original
# event or a missing production instrument stays visible in the grade.
REQUIRED = {
    "P09": "full_partitions reversible_delta bridge split merge diagonal resize ordered_response",
    "P10": "join project union select safe_difference recursive_closure shared_binding repeated_path",
    "P11": "boolean_exists count rational marginal signed invalid_algebra_rejected",
    "P12": "per_input possible guaranteed probability nonvacuous cross_time empirical_open revoked",
    "P13": "set attribute condition object mechanism time unknowns provenance consumer",
    "P14": "joint_enumeration shared_binding unknowns selection_after_conflict",
    "P15": "canonical_hit changed_domain empty_then_added scoped_concurrent content_collision",
    "P16": "boolean_atdd rational_ttn signed variable_split exists_not_sum",
    "P17": "large_relation compressed_input native_build no_dense_expansion actual_update cost peak_bytes",
    "P18": "historic_partition same_color_split internal_response proposed_parts consumed_parts distinction",
    "P19": "multicolor nonadjacent ordered_motion joint_role residual competition distinction",
    "P20": "click_support remote_support rival_roles selected_distinction scoped_feedback numeric_domain",
    "P21": "first_level relation delayed_observed no_change_pending separate_windows numeric_phase",
    "P22": "direct_1_7 legal_points visited untested blocked initial_frontier resume_cursor",
    "P23": "frontier control experiment common_choice competing_ready unchosen_retained shared_settlement",
    "P24": "frozen_old_use original_counterexample scope_withdrawal revised_binding changed_next confirmed_next",
    "P25": "new_set repeated_expression co_change conflict residual distinction typed_reverse_binding",
    "P33": "query_equivalence nonempty empty_scope history_similarity heldout_counterexample index_revision",
    "P34": "two_task_families sequence branch repeat source_ast public_guard loop_exit ports",
    "P36": "corpus native_search published adopted binding local_variable step_control qualified_output revision subsequent_use same_program_chain",
    "I01": "locked_json locked_compose request_roundtrip worker_roundtrip canonical null false zero unicode absent",
    "I02": "installed_pins locks source binary license internal_finch actual_consumer",
    "I03": "galley_join projection boolean_or distinct_count repeated_path consumer",
    "I04": "completed unsupported invalid_input unknown failed incomplete value_zero value_empty live_consumer",
    "I05": "author_source native_build legal_domain nonempty empty counterexample boolean exact_rational",
    "I06": "boolean_or count condition eliminate rotation zero_variable one_variable actual_consumer",
    "I07": "leases independent_leases duplicate_release generation_restart stale_rejected late_batch",
    "I11": "sat unsat unknown empty_premise synthesized_ast training_replay heldout_replay interpreter",
    "I12": "joint_guard history_guard branch loop observed_bound heldout source_revision",
    "I14": "enumerated_states open_edge guarded_plan full_content_equal rebound confirmed_steps natural_collision",
    "I15": "relevant_change unrelated_preserved late_requalified atomic_versions original_preserved",
}
REQUIRED = {key: tuple(value.split()) for key, value in REQUIRED.items()}


def read(path):
    if path.parent.name == "checks":
        from scripts.v14_public_prefix import read_public_check
        return read_public_check(path.parent.parent, path.name)
    return json.loads(path.read_bytes())


def verify(value, reason):
    if not value:
        raise ValueError(reason)


class Evidence:
    def __init__(self):
        self.counts = defaultdict(Counter)
        self.examples = defaultdict(lambda: defaultdict(list))
        self.omitted = Counter()
        self.program_dimensions = defaultdict(set)
        self.count_updates = Counter()
        self.join_updates = Counter()
        self.join_consumers = []
        self.distinction_uses = []
        self.decoder_choices = None
        self.literal_batches = Counter()
        self.query_actions = {}
        self.query_outputs = set()
        self.query_costs = None
        self.guard_costs = Counter()

    def record(self, key, dimension, evidence):
        if dimension not in REQUIRED[key]:
            raise ValueError(f"Unknown {key} requirement {dimension}")
        self.counts[key][dimension] += 1
        if key == "P36":
            identity = (evidence["definition"], evidence["publication"], evidence.get("input_sha256") or evidence.get("corpus"))
            verify(all(identity), "Program evidence lost its published identity or original corpus")
            self.program_dimensions[identity].add(dimension)
        examples = self.examples[key][dimension]
        if len(examples) < 4 and evidence not in examples:
            examples.append(evidence)

    def result(self, game, receipts):
        result = {}
        for key, names in REQUIRED.items():
            missing = [name for name in names if not self.counts[key][name]]
            result[key] = (not missing, {"game": game, "confirmed_receipts": receipts,
                "required": names, "observations": dict(self.counts[key]), "missing": missing,
                "examples": dict(self.examples[key]), "operation_capture_omissions": dict(self.omitted)})
        _, details = result["P36"]
        programs = [dict(definition=d,publication=p,corpus=c,observed=sorted(names),
                         missing=sorted(set(REQUIRED["P36"])-names))
                    for (d,p,c),names in sorted(self.program_dimensions.items())]
        qualified = any(set(REQUIRED["P36"]) <= observed for observed in self.program_dimensions.values())
        result["P36"] = qualified, dict(details,programs=programs)
        if self.count_updates:
            passed, details = result["I03"]
            result["I03"] = passed, dict(details,count_updates=dict(self.count_updates))
        if self.query_costs is not None:
            result["I03"][1]["query_costs"] = self.query_costs
        if self.join_updates:
            result["I03"][1]["join_updates"] = dict(self.join_updates)
        if self.literal_batches:
            result["I06"][1]["literal_batches"] = dict(self.literal_batches)
        if self.guard_costs:
            result["P36"][1]["guard_search"] = dict(self.guard_costs)
        return result


def components(frame):
    height, width = len(frame), len(frame[0])
    owner, groups = {}, {}
    for y in range(height):
        for x in range(width):
            if (x, y) in owner:
                continue
            number, color = len(groups) + 1, frame[y][x]
            stack = [(x, y)]
            cells = groups[number] = set(stack)
            while stack:
                i, j = stack.pop()
                owner[i, j] = number
                for a, b in ((i-1,j), (i+1,j), (i,j-1), (i,j+1)):
                    if 0 <= a < width and 0 <= b < height and frame[b][a] == color and (a,b) not in cells:
                        cells.add((a,b))
                        stack.append((a,b))
    return owner, groups


def topology(before, after, left, right):
    if (len(before),len(before[0])) != (len(after),len(after[0])):
        return {"status":"incompatible_frame_domains","splits":[],"merges":[]}
    overlap = Counter((left[0][x,y], right[0][x,y]) for x,y in left[0] if before[y][x] == after[y][x])
    forward,backward=defaultdict(list),defaultdict(list)
    for (old,new),count in sorted(overlap.items()):
        forward[old].append([new,count]); backward[new].append([old,count])
    splits, merges = [], []
    for i, points in left[1].items():
        targets = forward[i]
        if len(targets) > 1:
            splits.append({"before":i,"after":targets,"lost":len(points)-sum(r[1] for r in targets)})
    for i, points in right[1].items():
        sources = backward[i]
        if len(sources) > 1:
            merges.append({"before":sources,"after":i,"gained":len(points)-sum(r[1] for r in sources)})
    return {"status":"observed_overlap","splits":splits,"merges":merges}


def geometry(state, public, event, prior, response, previous, replay):
    ref = event["event_id"]
    f = public/"grounding"/(ref+".json")
    record = read(f) if f.is_file() else {}
    stored = record.get("frames",[])
    if stored:
        verify(len(stored)==len(response["frame"]), "Grounding lost an ordered frame")
    independent_previous = previous
    continuous = prior and prior["game_id"]==response["game_id"] and prior["guid"]==response["guid"] and (
        prior["state"]=="NOT_FINISHED" and event["action"]["id"] and
        response.get("full_reset") is not True and prior["levels_completed"]==response["levels_completed"])
    prior_frame = prior["frame"][-1] if prior else None
    prior_ground = previous if continuous else None
    for phase, frame in enumerate(response["frame"]):
        point = {"event":ref,"phase":phase}
        right = components(frame)
        h, w = len(frame), len(frame[0])
        stage = stored[phase] if stored else {}
        digest = stage.get("members_sha256")
        if digest is not None:
            roots = {i:min(y*w+x for x,y in cells) for i,cells in right[1].items()}
            native = b"".join(roots[right[0][x,y]].to_bytes(2,"big")+bytes([frame[y][x]]) for y in range(h) for x in range(w))
            verify(sha256(native).hexdigest()==digest and stage["regions"]==len(roots)
                   and stage["shape"]==[h,w] and stage["frame"]==phase and record["response_blob"]==event["response_blob"],
                   "Original ownership or receipt identity disagrees with the published partition")
            state.record("P09","full_partitions",point)
            state.record("P18","historic_partition",point)
            if any(frame[y][x]==frame[y+1][x+1] and right[0][x,y]!=right[0][x+1,y+1]
                   for y in range(h-1) for x in range(w-1)):
                state.record("P09","diagonal",point)
            if len(response["frame"])>1:
                state.record("P09","ordered_response",point)
        if prior_frame is not None:
            same = h==len(prior_frame) and w==len(prior_frame[0])
            changes = [(x,y,prior_frame[y][x],frame[y][x]) for y in range(h) for x in range(w)
                       if prior_frame[y][x]!=frame[y][x]] if same else []
            if replay is not None:
                k = phase if prior else phase-1
                delta = replay["transitions"][k]
                if same:
                    actual = [(r["x"],r["y"],r["before"],r["after"]) for r in delta]
                    verify(actual==changes,"Public reversible delta differs from the two source frames")
                    if changes:
                        state.record("P09","reversible_delta",point)
                else:
                    verify(delta=={"before_shape":[len(prior_frame),len(prior_frame[0])],"after_shape":[h,w]},
                           "Resized frame was represented as a same-domain pixel delta")
            if prior_ground and "topology" in stage and (changes or not same):
                expected = topology(prior_frame,frame,prior_ground,right)
                verify(stage.get("topology")==expected,"Component overlap differs from the raw chronological frames")
                if same and changes and digest:
                    altered={(x,y) for x,y,_,_ in changes}
                    if any(cells&altered and cells-altered for cells in prior_ground[1].values()):
                        state.record("P18","internal_response",point)
                if not same and digest:
                    state.record("P09","resize",point)
                for area,tag in (("splits","split"),("merges","merge")):
                    if expected[area] and digest:
                        state.record("P09",tag,point)
                        if area=="splits":
                            state.record("P18","same_color_split",point)
                    if any(r.get("lost",r.get("gained"))==1 for r in expected[area]) and digest:
                        state.record("P09","bridge",point)
            # Historical archives may predate the scoped topology field.
            # Their real pixels are diagnostic input only for that responsibility.
        independent_previous = prior_ground = right
        prior_frame = frame
    return independent_previous


def key(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",",":"))


def public_read_set(rows, cutoff, sequence):
    return bool(rows) and all(r in sequence and sequence[r]<=sequence[cutoff] for r in rows)


def typed_join_input(table, scope):
    """Preserve the declared type of a value even where Python would equate True and 1."""
    def typed(sort, value):
        if sort == "Integer":
            return type(value) is int
        if sort == "Color":
            return type(value) is int and 0 <= value <= 15
        if sort == "Boolean":
            return type(value) is bool
        return isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", value) is not None

    columns = table["columns"]
    verify(table["scope"] == scope and table["role"] in ("observation", "prediction", "input")
           and all(type(table[flag]) is bool for flag in ("enumerated", "domain_complete", "closed", "witnesses_complete"))
           and all(len(pair) == 2 and pair[0] and pair[1] in ("before", "after", "timeless") for pair in columns),
           "Exact join changed its typed input or result")
    rows = {}
    for row in table["rows"]:
        values = row["values"]
        uid = key(values)
        verify(uid not in rows and len(values) == len(columns)
               and all(typed(c[0], v) for c, v in zip(columns, values))
               and type(row["valid"]) is bool and row["witness"] and row["sources"] == sorted(set(row["sources"])),
               "Exact join merged duplicate rows or changed the source type or proof")
        rows[uid] = row
    return rows


def check_join_layout(join, tables, output, layout, scope):
    verify(len(tables) == 2 and len(scope) == 5, "A binary join requires a scope and exactly two inputs")
    left, right = [t["columns"] for t in tables]
    header = left + right

    def matches(pair, a, b):
        return (isinstance(pair, (list, tuple)) and len(pair) == 2
                and all(type(x) is int and 0 <= x < len(t) for x, t in zip(pair, (a, b)))
                and a[pair[0]] == b[pair[1]])

    shared = layout["shared"]
    verify(all(matches(pair, left, right) for pair in shared) and len(set(map(tuple, shared))) == len(shared)
           and all(matches(pair, header, header) and pair[0] != pair[1] for pair in layout["distinct"])
           and all(type(k) is int and 0 <= k < len(header) for k in layout["output"])
           and len(set(layout["output"])) == len(layout["output"])
           and output["columns"] == [header[i] for i in layout["output"]],
           "Exact join changed a typed match, distinction, or ordered projection")
    context = join["context"]
    types = dict(left=[left[i][0] for i, _ in shared], right=[right[j][0] for _, j in shared])
    verify(context["types"] == types and key(context["layout"]) == key(layout) and context["before"] == scope[1]
           and type(context["cutoff"]) is int, "Exact join changed its physical request context")


def check_pair_sequence(join, backend):
    from tests.bench.v14_construction_process import exact_join_routes
    version = join["context"].get("pair_version")
    if version is None:
        verify(backend != "left_index", "Left postings are not available in the old join protocol")
        return
    n, m = len(join["left"]), len(join["right"])
    verify(version == "exact-row-pairs/v3" and backend in exact_join_routes(n, m, version),
           "Indexed pair route changed its contract")
    pairs = join["pairs"]
    order = (lambda p: (p[1], p[0])) if max(n, m) > 32 else tuple
    verify(pairs == sorted(pairs, key=order), "Join reordered the original witnesses")


def checked_join_operation(info):
    from tests.bench.v14_construction_process import verify_join_pair_material

    join=info["join"]
    tables, output, layout=info["inputs"],info["output"],info["layout"]
    left,right=join["left"],join["right"]
    backend=info["backend"]
    if (backend not in ("index","left_index","galley","scan","empty_input") or (backend=="empty_input")!=(not left or not right)
            or backend=="scan" and len(left)*len(right)>4096
            or any(t["scope"]!=info["scope"] for t in [*tables,output])):
        raise ValueError("Exact join route or evaluation scope differs from its input")
    ordered=[left,right]
    check_join_layout(join, tables, output, layout, info["scope"])
    input_rows = [typed_join_input(t, info["scope"]) for t in tables]
    if any(len(values)!=len(rows) or set(map(key,values))!=rows.keys() for values,rows in zip(ordered,input_rows)):
        raise ValueError("Exact join certificate refers to different original input rows")
    for flag in ("enumerated","domain_complete","witnesses_complete"):
        if output[flag] is not all(t[flag] for t in tables):
            raise ValueError("Exact join changed its source completeness")
    if any(t["closed"]!=(t["enumerated"] and t["domain_complete"]) or t["closed"]!=(t["completion_ref"] is not None)
           for t in [*tables,output]):
        raise ValueError("An unread relation was closed by its empty output")
    roles={t["role"] for t in tables}
    role="prediction" if "prediction" in roles else "input" if "input" in roles else "observation"
    if output["role"]!=role:
        raise ValueError("Exact join changed its observation or prediction role")
    left_keys=[[x[i] for i,_j in layout["shared"]] for x in left]
    right_keys=[[y[j] for _i,j in layout["shared"]] for y in right]
    pairs,_=verify_join_pair_material(left_keys,right_keys,join["pairs"])
    check_pair_sequence(join, backend)
    read_proofs={}

    def witness(kind, parents, detail):
        body=dict(kind=kind,parents=sorted(set(parents)),detail=detail,event_reads=[],scope=info["scope"])
        ref="witness-"+sha256(key(body).encode()).hexdigest()
        read_proofs[ref]=body
        return ref

    projected={}
    for l,r in pairs:
        x,y=left[l-1],right[r-1]
        both=x+y
        if any(both[a]==both[b] for a,b in layout["distinct"]):
            continue
        value=key([both[i] for i in layout["output"]])
        parents=[input_rows[0][key(x)]["witness"],input_rows[1][key(y)]["witness"]]
        conjunction=witness("and",parents,[layout["shared"],layout["output"],layout["distinct"],both])
        sources=set(input_rows[0][key(x)]["sources"])|set(input_rows[1][key(y)]["sources"])
        group=projected.setdefault(value,dict(proofs=set(),sources=set(),valid=False))
        group["proofs"].add(conjunction)
        if input_rows[0][key(x)]["valid"] and input_rows[1][key(y)]["valid"]:
            group["valid"]=True
            group["sources"].update(sources)
    actual = typed_join_input(output, info["scope"])
    if actual.keys() != projected.keys():
        raise ValueError("Exact join delivered a different projected row set")
    for value,row in actual.items():
        paths=projected[value]
        ref=next(iter(paths["proofs"])) if len(paths["proofs"])==1 else witness("or",paths["proofs"],None)
        if row["witness"]!=ref or row["valid"] is not paths["valid"] or set(row["sources"])!=paths["sources"]:
            raise ValueError("Exact join lost a contributing witness or its complete support")
    if output["closed"] and witness("join_complete",[t["completion_ref"] for t in tables],layout)!=output["completion_ref"]:
        raise ValueError("Exact join changed its original completion witness")
    sources = sorted({s for t in [*tables, output] for r in t["rows"] for s in r["sources"]})
    if sources != info["sources"] or read_proofs != info["proof"]:
        raise ValueError("Exact join proof no longer preserves all distinct source combinations")
    return join.get("request")


def join_projection_support(left, right, layout):
    """Recover all contributing row pairs independently of the delivered pair order."""
    indexed = defaultdict(list)
    for row,proof in right.items():
        indexed[tuple(row[j] for _,j in layout["shared"])].append((row,proof))
    paths, groups = {}, defaultdict(set)
    for x,px in left.items():
        shared = tuple(x[i] for i,_ in layout["shared"])
        for y,py in indexed.get(shared,()):
            row = x+y
            if any(row[i] == row[j] for i,j in layout["distinct"]):
                continue
            value = tuple(row[i] for i in layout["output"])
            paths[x,y] = (px,py)
            groups[value].add((x,y,px,py))
    return paths,groups


def join_projection_delta(current, previous, layout):
    """Compare endpoints of one atomic batch, including proof-only edits on either side."""
    new, groups = join_projection_support(*current[:2],layout)
    old, prior = ({},{}) if previous is None else join_projection_support(*previous[:2],layout)
    common = new.keys() & old.keys()
    carried = sum(new[p] == old[p] for p in common)
    retained = {out for out in groups.keys() & prior.keys() if groups[out] == prior[out]}
    edits = dict(inserted=len(new)-len(common),removed=len(old)-len(common),
                 replaced=len(common)-carried,carried=carried,
                 rebuilt_outputs=len(groups)-len(retained),retained_outputs=len(retained),
                 completion_changed=previous is not None and previous[2] != current[2])
    work = Counter(contributing_pairs=len(new),output_rows=len(groups),
                   many_to_one_outputs=sum(len(paths)>1 for paths in groups.values()),
                   removed_outputs=len(prior.keys()-groups.keys()),
                   inserted_outputs=len(groups.keys()-prior.keys()),
                   changed_outputs=len(groups.keys() & prior.keys())-len(retained))
    if previous is not None:
        work["both_inputs_changed"] = int(all(previous[i] != current[i] for i in (0,1)))
    return edits,work,retained


def join_maintenance_input(info, cutoff):
    join, tables, output, layout = info["join"],info["inputs"],info["output"],info["layout"]
    context, update = join["context"],join["maintenance"]
    request, term, scope = update["request"],update["term"],info["scope"]
    identity = [request[k] for k in ("scope","cutoff","binding","slots","purpose","program","range")]
    slots,binding = request["slots"],request["binding"]
    bound = (type(binding) is int and 0 <= binding < len(slots) or
             isinstance(binding,list) and len(binding) == 2 and binding[0] == "before-roles" and
             type(binding[1]) is int and binding[1] == len(slots) > 0 and slots == ["SceneBefore"]*len(slots))
    verify(type(update["version"]) is int and update["version"] == 1 and
           len(join["left"]) + len(join["right"]) + 2*len(join["pairs"]) <= 4096 and
           bound and request["ref"] == semantic_digest(identity) and len(scope) == 5 and request["scope"] == scope and
           scope[1] == context["before"] == cutoff and type(request["cutoff"]) is int and
           type(context["cutoff"]) is int and request["cutoff"] == context["cutoff"] and
           request["purpose"] in ("observation","prediction") and
           (request["purpose"] != "prediction" or scope[-1] == "before") and
           all(v is None for v in request["range"]) and context["layout"] == layout,
           "Join update changed its original request, phase or cutoff")
    headers = [[t["columns"],t["role"]] for t in tables]
    material = ["joined-pairs/v1",request["ref"],term,context["definitions"],layout,headers]
    columns = tables[0]["columns"] + tables[1]["columns"]
    verify(len(set(map(tuple,layout["shared"]))) == len(layout["shared"]) and
           all(type(i) is int and type(j) is int and 0 <= i < len(tables[0]["columns"]) and
               0 <= j < len(tables[1]["columns"]) for i,j in layout["shared"]) and
           all(type(i) is int and type(j) is int and 0 <= i < len(columns) and 0 <= j < len(columns) and
               i != j and columns[i] == columns[j] for i,j in layout["distinct"]) and
           all(type(i) is int and 0 <= i < len(columns) for i in layout["output"]),
           "Join maintenance changed a shared, distinct or projected column")
    def sort(t):
        return "rel_"+semantic_digest(dict(kind="relation",version="relation-columns-v1",columns=t["columns"]))
    operator = "op_"+semantic_digest(["operator-v1",list(map(sort,tables)),sort(output),[0,1],
                                     "relation-operators-v1",dict(kind="Join",layout=layout)])
    definitions = context["definitions"]
    verify(update["instance"] == semantic_digest(material) and term.startswith("("+operator+" ") and
           (term in request["program"] or definitions and definitions[0] in re.findall(r"[^()\s]+",request["program"])) and
           context["types"] == dict(left=[tables[0]["columns"][i][0] for i,_ in layout["shared"]],
                                    right=[tables[1]["columns"][j][0] for _,j in layout["shared"]]),
           "Join update lost a typed operand, role binding or definition")
    operands, sources = [],set()
    for table in [*tables,output]:
        rows = {tuple(row["values"]):row["witness"] for row in table["rows"]}
        verify(len(rows) == len(table["rows"]) and all(len(row) == len(table["columns"]) for row in rows) and
               all(type(row["valid"]) is bool and row["witness"] for row in table["rows"]),
               "Join update merged two different rows or lost a proof")
        operands.append(rows)
        sources.update(ref for row in table["rows"] for ref in row["sources"])
    verify(sorted(sources) == info["sources"], "Join maintenance changed the union of its row proof sources")
    return (*operands[:2],tuple(t["completion_ref"] for t in tables)),operands[2]


def checked_join_maintenance(ref, original, sequence):
    """Verify one transition from two original operations without replaying its ancestry."""
    info, cutoff = original(ref,kinds=("Join",))
    update = info["join"]["maintenance"]
    readable = public_read_set(info["sources"], cutoff, sequence)
    if not readable:
        # Public joins were already checked by finite_relation. Incomplete
        # operations still need an exact proof calculation.
        checked_join_operation(info)
    current, outputs = join_maintenance_input(info,cutoff)
    previous = update["previous"]
    prior = None
    prior_outputs = {}
    if previous is not None:
        verify(isinstance(previous,str) and re.fullmatch(r"[a-f0-9]{64}",previous) and previous != ref,
               "Invalid previous join operation address")
        old, before = original(previous,kinds=("Join",))
        verify(before == cutoff and old.get("join",{}).get("maintenance",{}).get("instance") == update["instance"],
               "Join update used a different cutoff or instance")
        checked_join_operation(old)
        prior, prior_outputs = join_maintenance_input(old,before)
        readable &= public_read_set(old["sources"],before,sequence)
    edits, work, retained = join_projection_delta(current,prior,info["layout"])
    metadata = ("version","request","term","instance","previous")
    verify(key(update) == key(dict(edits,**{name:update[name] for name in metadata})) and
           len(outputs) == work["output_rows"] and
           all(outputs[value] == prior_outputs[value] for value in retained),
           "Join update changed a contribution, retained proof, output group or completion")
    work.update({name:int(value) for name,value in edits.items()})
    work["initial" if prior is None else "incremental"] += 1
    work["unread_sources"] += int(not readable)
    work["incomplete_output"] += int(not (info["output"]["closed"] and info["output"]["witnesses_complete"]))
    work["invalid_output_rows"] += sum(not row["valid"] for row in info["output"]["rows"])
    return work


def three_join_paths(rows, inner, outer):
    """Original binary order, including every origin hidden by the first projection."""
    a, b, c = rows
    groups = defaultdict(list)
    triples, inner_pairs = [], 0
    for i, x in enumerate(a, 1):
        for j, y in enumerate(b, 1):
            if any(x[u] != y[v] for u, v in inner["shared"]):
                continue
            inner_pairs += 1
            verify(inner_pairs <= 4096, "Three-input join exceeded its inner pair budget")
            both = x + y
            projected = tuple(both[p] for p in inner["output"])
            for k, z in enumerate(c, 1):
                if all(projected[u] == z[v] for u, v in outer["shared"]):
                    triples.append([i, j, k])
                    verify(len(triples) <= 4096, "Three-input join exceeded its output budget")
            if all(both[u] != both[v] for u, v in inner["distinct"]):
                groups[projected].append((i, j))
    matches = defaultdict(list)
    for projected in groups:
        for k, z in enumerate(c, 1):
            both = projected + tuple(z)
            if (all(projected[u] == z[v] for u, v in outer["shared"]) and
                    all(both[u] != both[v] for u, v in outer["distinct"])):
                matches[tuple(both[p] for p in outer["output"])].append((projected, k))
    return inner_pairs, triples, groups, matches


def three_join_output_digest(table):
    """Canonical relation material independently reconstructed from delivered row proofs."""
    rows = sorted((dict(key=r["values"], value=r["witness"]) for r in table["rows"]), key=lambda r: key(r["key"]))
    return semantic_digest(dict(rows=rows, **{name: table[name] for name in
        ("columns", "enumerated", "domain_complete", "witnesses_complete", "completion_ref")}))


def checked_path_support(fragment, inner, outer, triples):
    """Rebuild degrees from row comparisons, independently of the indexed implementation."""
    rows = fragment["rows"]
    middle = fragment["middle"]-1
    primary, side, tail = rows[middle], rows[1-middle], rows[2]
    offset = len(rows[0][0]) if middle == 1 else 0
    shared = inner["shared"]
    bridges = [(inner["output"][i]-offset, j) for i,j in outer["shared"]]
    stopped, excluded, live = [], [], []
    for i, row in enumerate(primary, 1):
        a = sum(all(row[p[middle]] == candidate[p[1-middle]] for p in shared) for candidate in side)
        if not a:
            stopped.append(i)
            continue
        b = sum(all(row[x] == candidate[y] for x,y in bridges) for candidate in tail)
        if b:
            live.append([i, a, b])
        else:
            excluded.append(i)
    support = dict(stopped=stopped, excluded=excluded, live=live)
    index = None
    if fragment["triples"] is not None:
        index = dict(first=sorted({t[1-middle] for t in triples}), last=sorted({t[2] for t in triples}))
    verify(key(support) == key(fragment["support"]) and key(index) == key(fragment["index"]),
           "Three-input join changed the first failing key, degree or retained index")


def checked_three_join_routes(delivery, backend, sizes, contracted, output, pair_version="exact-row-pairs/v1",
                              alternate_backend="galley"):
    from tests.bench.v14_construction_process import exact_join_routes
    n, m, projected, k = sizes
    paired = delivery["paired"]
    binary = delivery["binary"]
    verify(type(delivery["ordinal"]) is int and delivery["ordinal"] > 0 and type(paired) is bool and
           backend in ("binary", alternate_backend) and contracted == (paired or backend == alternate_backend) and
           isinstance(binary, list) and len(binary) == (2 if paired or backend == "binary" else 0) and
           delivery["output"] == output, "Three-input join did not deliver the recorded physical result")
    for route, (left, right) in zip(binary, [(n,m), (projected,k)]):
        expected, alternate = exact_join_routes(left, right, pair_version)
        verify(route == expected if paired or expected == "empty_input" else route in (expected, alternate),
               "Three-input join changed a binary stage")
    operands = delivery["operands"]
    if paired:
        selected = "alternative" if backend == alternate_backend else "direct"
        verify(isinstance(operands, dict) and operands.get("context") is None and
               operands[selected]["sha256"] == output, "Three-input join selected a different paired output")
    else:
        verify(operands is None, "An unpaired delivery claimed a new comparison")


def checked_three_join(info, cutoff):
    fragment, layout, scope = info["fragment"], info["layout"], info["scope"]
    inner, outer = layout["inner"], layout["outer"]
    request, tables, output = fragment["request"], info["inputs"], info["output"]
    identity = [request[k] for k in ("scope", "cutoff", "binding", "slots", "purpose", "program", "range")]
    indexed = fragment["version"] == "exact-row-triples/v3"
    modern = indexed or fragment["version"] == "exact-row-triples/v2"
    verify((modern or fragment["version"] == "exact-row-triples/v1" and "delivery" not in fragment) and fragment["galley"] == "0.2.2" and
           isinstance(fragment["generation"], str) and fragment["generation"] and
           fragment["scheduler"] == ("supported_paths" if indexed else "adaptive") and (modern or info["backend"] == "galley") and
           request["ref"] == semantic_digest(identity) and request["scope"] == scope and
           request["purpose"] == "observation" and request["slots"] == ["SceneBefore"] and request["binding"] == 0 and
           all(v is None for v in request["range"]) and scope[:2] == ["visible-frame", cutoff] and scope[-1] == "before"
           and info["sources"] == [cutoff] and len(tables) == 3, "Invalid three-input query scope or physical route")
    for table in [*tables, output]:
        verify(table["scope"] == scope and table["role"] == "observation" and
               all(table[k] is True for k in ("closed","enumerated","domain_complete","witnesses_complete","completion_valid")) and
               table["completion_sources"] == [cutoff] and
               all(r["valid"] is True and r["sources"] == [cutoff] for r in table["rows"]),
               "A three-input relation is missing its original evidence")

    def check_layout(left, right, plan):
        cols = left + right
        verify(plan["shared"] and len(set(map(tuple,plan["shared"]))) == len(plan["shared"]) and
               all(type(i) is int and type(j) is int and 0 <= i < len(left) and 0 <= j < len(right)
                   and left[i] == right[j] for i, j in plan["shared"]) and
               all(type(i) is int and type(j) is int and 0 <= i < len(cols) and 0 <= j < len(cols) and i != j
                   and cols[i] == cols[j] for i, j in plan["distinct"]) and
               len(set(plan["output"])) == len(plan["output"]) and
               all(type(i) is int and 0 <= i < len(cols) for i in plan["output"]),
               "Three-input join changed a typed key or projection")
        return [cols[i] for i in plan["output"]]

    a, b, c = headers = [t["columns"] for t in tables]
    ab = check_layout(a, b, inner)
    verify(output["columns"] == check_layout(ab, c, outer), "Three-input join changed its result header")
    owners = {1 if inner["output"][i] < len(a) else 2 for i, _ in outer["shared"]}
    verify(owners == {fragment["middle"]}, "Three-input contraction mixed incompatible second keys")
    rows = fragment["rows"]
    n, m, k = map(len, rows)
    verify(min(n,m,k) > 0 and max(n,m) > 32 and n+m+k <= 4096 and n*m*k <= 2**22,
           "Three-input contraction exceeded its trial budget")
    left, middle, width = (n,m,len(a)) if owners == {2} else (m,n,0)
    x = {tuple(row[i] for i,_ in inner["shared"]) for row in rows[0]}
    x.update(tuple(row[j] for _,j in inner["shared"]) for row in rows[1])
    y = {tuple(row[inner["output"][i]-width] for i,_ in outer["shared"]) for row in rows[fragment["middle"]-1]}
    y.update(tuple(row[j] for _,j in outer["shared"]) for row in rows[2])
    verify(middle*max(len(x)*len(y), left*len(y), k*len(x)) <= 2**22,
           "Three-input contraction used an unbounded intermediate")

    def witness(kind, parents, detail, events=()):
        return "witness-" + semantic_digest(dict(kind=kind, parents=sorted(set(parents)), detail=detail,
                                                  event_reads=events, scope=scope))

    def sort_id(columns):
        return "rel_" + semantic_digest(dict(kind="relation", version="relation-columns-v1", columns=columns))

    def call(kind, inputs, result, plan, *args):
        name = "op_" + semantic_digest(["operator-v1",inputs,sort_id(result),list(range(len(inputs))),
                                        "relation-operators-v1",dict(kind=kind,layout=plan)])
        return "(" + " ".join([name,*args]) + ")"

    refs, terms = [], []
    for i, (name, values, table) in enumerate(zip(fragment["names"], rows, tables, strict=True)):
        columns = table["columns"]
        original = {key(r["values"]):r["witness"] for r in table["rows"]}
        verify(len(values) == len(original) == len(table["rows"]) and set(map(key,values)) == original.keys() and
               all(len(x) == len(columns) and original[key(x)] == witness("atom", [], [name,x], [cutoff])
                   for x in values), "Three-input join substituted a source row or proof")
        refs.append([original[key(x)] for x in values])
        term = call("Atom", ["SceneBefore"], columns, dict(name=name,phase="before"), "$0")
        selection = fragment["selection"] if i == 2 else None
        full = sorted(values, key=key) if selection is None else fragment["full_third"]
        completion = witness("finite_domain", [], [name,columns,full], [cutoff])
        if selection is not None:
            verify(selection.get("right") is None and full == sorted(full,key=key) and
                   len(full) == len(set(map(key,full))) and n+m+len(full) <= 4096 and
                   [r for r in full if r[selection["left"]] == selection["value"]] == sorted(values,key=key),
                   "Three-input join changed its positive filter or domain")
            completion = witness("SelectEqual_complete", [completion], selection)
            term = call("SelectEqual", [sort_id(columns)], columns, selection, term)
        verify(table["completion_ref"] == completion, "Three-input join lost a complete input domain")
        terms.append(term)
    first = call("Join", [sort_id(a),sort_id(b)], ab, inner, *terms[:2])
    root = call("Join", [sort_id(ab),sort_id(c)], output["columns"], outer, first, terms[2])
    verify(root == fragment["term"] and root in request["program"], "Three-input join escaped the executed typed expression")
    binary = [dict(key=name, value=inner[name]) for name in sorted(inner)]
    types = dict(left=[a[i][0] for i,_ in inner["shared"]], right=[b[j][0] for _,j in inner["shared"]])
    pair_version = fragment.get("pair_version", "exact-row-pairs/v1")
    verify(pair_version in ("exact-row-pairs/v1", "exact-row-pairs/v2", "exact-row-pairs/v3"), "Unknown binary stage version")
    previous = dict(scope=semantic_digest(["exact-relation-join",pair_version,fragment["galley"],"default",types,binary]),
                    left=semantic_digest([[row[i] for i,_ in inner["shared"]] for row in rows[0]]),
                    right=semantic_digest([[row[j] for _,j in inner["shared"]] for row in rows[1]]))
    contract = [fragment["version"], fragment["galley"], fragment["scheduler"], layout, headers]
    if pair_version == "exact-row-pairs/v3":
        contract.append(pair_version)
    verify(fragment["previous"] == semantic_digest(previous) and type(fragment["repeats"]) is int and fragment["repeats"]>0 and
           fragment["scope"] == semantic_digest(contract) and
           fragment["dependencies"] == sorted(semantic_digest([i,r]) for i,r in enumerate(rows,1)),
           "Three-input join changed the ordered keys of its physical comparison")
    count, triples, groups, matches = three_join_paths(rows, inner, outer)
    contracted = fragment["triples"] is not None
    verify((modern and not contracted or key(triples) == key(fragment["triples"])) and
           fragment["sizes_join"] == dict(inner=count,triples=len(triples)) and
           0 < len(triples) < count and n+m+k+count+len(triples) <= 4096,
           "Three-input join lost an origin or fabricated a pruning opportunity")

    def union(proofs):
        return next(iter(proofs)) if len(proofs) == 1 else witness("or",proofs,None)

    def combined(left, right, plan, source):
        return witness("and",[left,right],[plan["shared"],plan["output"],plan["distinct"],source])

    intermediate = {p:union({combined(refs[0][i-1],refs[1][j-1],inner,rows[0][i-1]+rows[1][j-1])
                             for i,j in pairs}) for p,pairs in groups.items()}
    expected = {p:union({combined(intermediate[q],refs[2][j-1],outer,list(q)+rows[2][j-1])
                        for q,j in pairs}) for p,pairs in matches.items()}
    first_complete = witness("join_complete", [t["completion_ref"] for t in tables[:2]], inner)
    verify(output["completion_ref"] == witness("join_complete", [first_complete,tables[2]["completion_ref"]], outer) and
           len(output["rows"]) == len(expected) and
           {tuple(row["values"]):row["witness"] for row in output["rows"]} == expected,
           "Three-input join changed a projected result, alternative proof, or completion")
    if indexed:
        checked_path_support(fragment, inner, outer, triples)
    else:
        verify("index" not in fragment and "support" not in fragment, "Unversioned three-way index")
    if modern:
        checked_three_join_routes(fragment["delivery"], info["backend"], (n,m,len(groups),k), contracted,
                                  three_join_output_digest(output), pair_version, "indexed_paths" if indexed else "galley")


def finite_relation(info, op, state, ref):
    tables, out, layout = info["inputs"], info["output"], info["layout"]
    rows = [set(tuple(map(key,r["values"])) for r in t["rows"]) for t in tables]
    actual = {tuple(map(key,r["values"])) for r in out["rows"]}
    first = rows[0]
    duplicate = False
    if op=="Join":
        if "join" in info:
            checked_join_operation(info)
        shared, output = layout["shared"], layout["output"]
        paths = [tuple((x+y)[i] for i in output) for x in first for y in rows[1]
                 if all(x[i]==y[j] for i,j in shared) and all((x+y)[i]!=(x+y)[j] for i,j in layout["distinct"])]
        expected, duplicate = set(paths), len(paths)!=len(set(paths))
    elif op in ("Project","Rename"):
        paths = [tuple(r[i] for i in layout["columns"]) for r in first]
        expected, duplicate = set(paths),len(paths)!=len(set(paths))
    elif op=="SelectEqual":
        expected = {r for r in first if r[layout["left"]]==(r[layout["right"]] if layout.get("right") is not None else key(layout["value"]))}
    elif op=="Union":
        expected = set.union(*rows)
    elif op=="SafeNegate":
        expected = rows[1]-first if all(t["closed"] for t in tables) else set()
    elif op=="CountDistinct":
        expected = {g+(key(len({tuple(r[k] for k in layout["distinct"]) for r in first if
            tuple(r[i] for i in layout["groups"])==g})),) for g in rows[1]} if all(t["closed"] for t in tables) else set()
    elif op=="TransitiveClosure":
        expected = set(first)
        while True:
            more = {(x,z) for x,y in expected for a,z in first if y==a}-expected
            if not more:
                break
            expected.update(more)
    else:
        return
    verify(actual==expected, "Finite relation result differs from direct enumeration: "+op)
    name = {"Join":"join","Project":"project","Union":"union","SelectEqual":"select","SafeNegate":"safe_difference",
            "TransitiveClosure":"recursive_closure"}.get(op)
    if name:
        state.record("P10",name,ref)
    if op=="Join" and layout["shared"] and actual:
        state.record("P10","shared_binding",ref)
    if duplicate:
        state.record("P10","repeated_path",ref)
    if op=="Join" and info["backend"]=="galley" and (actual or info.get("join",{}).get("request")):
        state.record("I03","galley_join",ref)
        state.record("I03","consumer",ref)
        if duplicate:
            state.record("I03","repeated_path",ref)
            state.record("I03","boolean_or",ref)
        if len(layout["output"])<sum(len(t["columns"]) for t in tables):
            state.record("I03","projection",ref)
    if op=="CountDistinct" and actual and info.get("count_update",{}).get("delivery",{}).get("available",True):
        state.record("P11","count",ref)
        state.record("I03","distinct_count",ref)


@lru_cache(maxsize=3)
def count_support_model(bound):
    states = list(product(range(3), repeat=bound))
    labels = [(kind, i, proof) for i in range(1, bound+1) for kind, proof in
              (("delete", 0), ("insert", 1), ("insert", 2), ("replace", 1), ("replace", 2))]

    def query(state):
        return dict(present=any(state), proofs=tuple(sorted(set(state)-{0})))

    def step(state, label):
        kind, i, proof = label
        previous = state[i-1]
        if not (previous == 0 if kind == "insert" else previous != 0 and previous != proof):
            return None
        successor = state[:i-1] + (proof,) + state[i:]
        return successor, dict(count_delta=int(any(successor))-int(any(state)), proofs=query(successor)["proofs"])

    def classes(signatures):
        groups = {}
        return {state:groups.setdefault(key(signature), len(groups)) for state, signature in zip(states, signatures)}

    refined = classes(query(state) for state in states)
    while True:
        current = classes((refined[state], [None if (edge := step(state, label)) is None else
                          (edge[1], refined[edge[0]]) for label in labels]) for state in states)
        if current == refined:
            break
        refined = current
    return states, labels, query, step, refined


def count_candidates(query):
    return {"projection_exists":any, "group_support_count":lambda s:sum(value != 0 for value in s),
            "projected_witnesses":query, "row_witnesses":tuple}


@lru_cache(maxsize=3)
def count_necessity(bound):
    states, _, query, _, stable = count_support_model(bound)
    candidates = count_candidates(query)
    clauses, sources = [], []
    for i, left in enumerate(states):
        for right in states[i+1:]:
            if stable[left] == stable[right]:
                continue
            sources.append([list(left), list(right)])
            clauses.append([j for j, view in enumerate(candidates.values(), 1) if view(left) != view(right)])
    cover = minimal_distinction_cover(clauses, sources)
    return dict(status=cover["status"], selected=cover["selected"], deletion=cover["deletion"],
                requirements=len(clauses), digest=semantic_digest(cover["requirements"]))


def derived_count_keys(rows, width, groups, distinct, *, identity_only=False, search_decoders=False):
    """Reconstruct collisions directly from ordered source tuples, independent of the execution state."""
    base = list(dict.fromkeys([*groups, *distinct]))
    omitted = [i for i in range(width) if i not in base]
    n = len(rows)
    if not identity_only and (not omitted or n < 2):
        return dict(status="no_reduction")
    if width > 16 or n > 4096 or n*width > 32768:
        return dict(status="work_limit")
    ordered = sorted(rows, key=key)

    def cover_for(fixed, candidates, target):
        requirements, sources = [], []
        while len(sources) <= 64:
            cover = minimal_distinction_cover(requirements, sources)
            selected = [candidates[i-1] for i in cover["selected"]]
            partition = {}
            for i, row in enumerate(ordered):
                group = tuple(row[c] for c in fixed+selected)
                j = partition.setdefault(group, i)
                if any(ordered[j][c] != row[c] for c in target):
                    requirements.append([k for k,c in enumerate(candidates,1) if ordered[j][c] != row[c]])
                    sources.append([j+1,i+1])
                    break
            else:
                return selected, cover
        return None

    first = cover_for(base, omitted, omitted)
    if first is None:
        return dict(status="work_limit")
    extra, identity = first
    if identity_only:
        return dict(selected=extra, proof=identity)
    retained = base + extra
    residual = [i for i in omitted if i not in extra]
    if not residual:
        return dict(status="all_columns", identity=identity)
    second = cover_for([], retained, residual)
    if second is None:
        return dict(status="work_limit")
    determinant, decoder = second
    search = {}
    if search_decoders:
        from tests.bench.v18_decoder_search import choose_decoder
        winner, family = choose_decoder(ordered, retained, residual, determinant, decoder)
        if winner != determinant:
            refined = cover_for([], family["order"], residual)
            verify(refined is not None and refined[0] == winner, "Winning decoder lacks its own deletion proof")
            determinant, decoder = refined
        search["decoder_family"] = family
    entries = len({tuple(row[c] for c in determinant) for row in rows})
    original = n*(width+1)
    encoded = (n*(len(retained)+1) if extra else 0) + entries*(len(determinant)+len(residual)+1)
    layout = dict(retained=retained, residual=residual, determinant=determinant, indexed=bool(extra))
    return dict(status="lossless" if encoded<original else "not_smaller", layout=layout, identity=identity,
                decoder=decoder, entries=entries, original=original, encoded=encoded, **search)


def checked_count_method(info):
    update, method, layout = info["count_update"], info["count_method"], info["layout"]
    certificate, omitted = update["certificate"], update["omitted"]
    columns = info["inputs"][0]["columns"]
    bound = 1 if not omitted else 2 if len(omitted) == 1 and columns[omitted[0]][0] == "Boolean" else 3
    states, labels, query, step, stable = count_support_model(bound)
    verify(certificate["bound"] == bound and certificate["states"] == len(states) and
           certificate["labels"] == len(labels) and certificate["complete"] is True,
           "Grouped count trained over a different typed relation domain")
    deletion = certificate["distinction"]
    if bound == 1:
        verify(deletion is None, "An injective count claimed duplicate-row deletion support")
    else:
        left, right = bound-1, bound
        verify((deletion["left"], deletion["right"], deletion["round"]) == (left,right,bound-1),
               "Grouped count changed its duplicate-row distinction")
        formula = deletion["formula"]
        for _ in range(bound-2):
            left, right = left-1, right-1
            verify((formula["kind"], formula["label"], formula["left"], formula["right"]) ==
                   ("successor", "delete_one", left, right), "Grouped count changed an equal first deletion")
            formula = formula["continuation"]
        verify((formula["kind"], formula["label"], formula["left"], formula["right"]) ==
               ("output", "delete_one", -1, 0), "Grouped count changed the distinguishing final deletion")
    candidates = count_candidates(query)
    verify([record["candidate"] for record in certificate["candidates"]] == list(candidates),
           "Grouped count lost a proposed relation summary")

    def distinguishes(left, right, formula):
        kind = formula["kind"]
        if kind == "query":
            a, b = query(left), query(right)
            return a != b and key([a,b]) == key([formula["left"],formula["right"]])
        label = tuple(formula["label"])
        if label not in labels:
            return False
        a, b = step(left, label), step(right, label)
        observed = key([formula["left"],formula["right"]])
        if kind == "legality":
            return (a is None) != (b is None) and observed == key([a is not None,b is not None])
        if a is None or b is None:
            return False
        if kind == "output":
            return a[1] != b[1] and observed == key([a[1],b[1]])
        return (kind == "successor" and a[1] == b[1] and observed == key([a[0],b[0]]) and
                distinguishes(a[0], b[0], formula["continuation"]))

    qualified = []
    for record in certificate["candidates"]:
        name = record["candidate"]
        summary = candidates[name]
        images = {}
        sufficient = all(images.setdefault(key(summary(state)), stable[state]) == stable[state] for state in states)
        if sufficient:
            qualified.append(name)
            verify(record["status"] == "sufficient" and record["distinction"] is None,
                   "Grouped count rejected a sufficient summary")
        else:
            verify(record["status"] == "refuted" and record["distinction"] is not None,
                   "Grouped count promoted an indistinguishable summary without refuting it")
            distinction = record["distinction"]
            a, b = tuple(distinction["left"]), tuple(distinction["right"])
            verify(a in stable and b in stable and key(summary(a)) == key(summary(b)) == key(distinction["summary"]) and
                   distinguishes(a, b, distinction["formula"]), "Grouped count supplied an invalid future distinction")
    selected = qualified[0] if qualified else None
    if update.get("count_dependency_version") in (1,2):
        necessity = count_necessity(bound)
        verify(key(certificate.get("necessity")) == key(necessity) and necessity["status"] == "covered" and
               necessity["selected"] == [list(candidates).index(selected) + 1],
               "Grouped count lost its minimal cover or private distinction")
    synthesized = update.get("count_synthesis_version", 0)
    verify(type(synthesized) is int and synthesized in (0,1,2), "Unknown count synthesis version")
    encoding = None
    if synthesized:
        rows = [tuple(row["values"]) for row in info["inputs"][0]["rows"]]
        derived = derived_count_keys(rows, len(columns), layout["groups"], layout["distinct"],
                                     search_decoders=update.get("count_dependency_version") == 2)
        verify(key(derived) == key(update["derivation"]), "Incorrect count collision, decoder, or retained column cost")
        if derived["status"] == "lossless":
            encoding = derived["layout"]
            verify(selected == "row_witnesses" and method["encodes"] == selected and
                   key(method["encoding"]) == key(encoding), "Count method lost a necessary unprojected column")
        verify(update["predecessor_program"] == (None if update["change"] is None else method["program"]["ref"]),
               "Count update changed its predecessor's compiled state layout")
    verify(selected == certificate["selected"] and method["state"] == ("keyed_witnesses" if encoding else selected)
           and method["status"] == "selected" and
           method["initialize"] == ("encode_live_rows" if encoding else "group_live_rows") and
           method["update"] == ("change_encoded_rows" if encoding else "change_effective_rows") and
           method["changes"] == ["insert", "delete", "replace_proof"] and
           method["required"] == ["proofs", "input_completion", "domain_completion"] and
           method["side_inputs"] == ["current_operand_rows", "current_group_rows", "current_completion_proofs"],
           "Grouped count executed a different method than its proof-bearing qualification")
    covered = layout["groups"] + layout["distinct"]
    inverse = [covered.index(i)+1 for i in range(len(columns))] if selected == "projected_witnesses" else None
    verify(method["inverse"] == inverse, "Grouped count changed how its projection reconstructs row identity")
    if update["evidence_version"] >= 3:
        domain = info["inputs"][1]["columns"]
        expected = count_method_program(columns, domain, layout, method["state"], inverse, encoding)
        verify(key(method["program"]) == key(expected) and
               method["executed"] == ("initial" if update["change"] is None else "step"),
               "Grouped count executed a different typed support body")


def count_method_program(columns, domain, layout, selected, inverse, encoding=None):
    layout = dict(columns=columns, domain=domain, groups=layout["groups"], distinct=layout["distinct"],
                  state=selected, inverse=inverse)
    version = "count-support-v2" if encoding else "count-support-v1"
    if encoding:
        layout["encoding"] = encoding

    def relation_sort(header):
        return "rel_" + semantic_digest(dict(kind="relation", version="relation-columns-v1", columns=header))

    def call(kind, *args):
        return dict(kind="Call", operator=kind, args=list(args))

    def param(index):
        return dict(kind="Param", index=index)

    operand, group_domain = map(relation_sort, (columns, domain))
    def nominal(name):
        return "prog_" + semantic_digest([version, name, layout])

    grouped, state, row_stream, edits, change = map(nominal, ("groups", "state", "rows", "edits", "change"))
    ports = {}

    def port(name, inputs, output):
        ports[name] = dict(inputs=inputs, output=output)
        return name

    group = port("group_live_rows", [operand, group_domain], grouped)
    compare = port("compare_live_rows", [row_stream, operand], edits)
    validated = nominal("decoded-edits") if encoding else edits
    apply = port("apply_live_row_edits", [state, validated, group_domain], change)
    stream = port("decode_keys" if encoding else "read_" + selected, [state], row_stream)
    delta = call(compare, call(stream, param(0)), param(1))
    grouped_body = call(group, param(0), param(1))
    if encoding:
        dictionary, index = map(nominal, ("decoder", "index"))
        decoder = call(port("build_decoder", [operand], dictionary), param(0))
        if encoding["indexed"]:
            keys = call(port("index_keys", [operand], index), param(0))
            init = call(port("bind_index", [grouped, dictionary, index], state), grouped_body, decoder, keys)
        else:
            init = call(port("bind_groups", [grouped, dictionary], state), grouped_body, decoder)
        edit = "edit_index_and_decoder" if encoding["indexed"] else "edit_decoder"
        delta = call(port(edit, [state, edits], validated), param(0), delta)
    elif selected == "projected_witnesses":
        init = call(port("keep_projected_witnesses", [grouped], state), grouped_body)
    else:
        init = call(port("retain_row_witnesses", [grouped, operand], state), grouped_body, param(0))
    initial = dict(parameters=[operand, group_domain], result=state, body=init)
    step = dict(parameters=[state, operand, group_domain], result=change,
                body=call(apply, param(0), delta, param(2)))
    material = dict(version=version, initial=initial, step=step, ports=ports)
    if encoding:
        material["encoding"] = encoding
    return dict(material, ref=semantic_digest(material))


def checked_count_unresolved(info):
    method, output = info["count_method"], info["output"]
    verify(method["status"] == "unresolved" and info["backend"] == "finite" and
           method["purpose"] in ("observation", "prediction") and type(method["cutoff"]) is int,
           "Grouped count claimed an unproved method")
    missing = [name for name, table in zip(("input", "domain"), info["inputs"])
               if table["completion_ref"] is None or method.get("count_synthesis_version")==1 and
               not all(table[k] is True for k in ("enumerated","domain_complete","witnesses_complete"))]
    if method["reason"] == "missing_completion":
        verify(missing and method["missing"] == missing and not output["rows"] and
               output["closed"] is False and output["completion_ref"] is None,
               "Grouped count treated an unknown completion as a result")
    else:
        verify(method["reason"] == "state_certificate" and not missing,
               "Grouped count did not identify its unresolved method obligation")


def count_dependency_version(public, field="count_dependency_version"):
    try:
        data, _ = read_public_file(public, "learning/session.json")
    except FileNotFoundError:
        return 0
    version = json.loads(data).get(field, 0)
    allowed = (0,1,2) if field in ("join_dependency_version", "count_dependency_version") else (0,1)
    verify(type(version) is int and version in allowed, "Unsupported relation dependency contract")
    return version


def reconstructed_count_state(rows, classes, encoding, *, bound_decoder=None):
    """Recover each original row and proof from a projected support and an inferred finite decoder."""
    keys, residual, lookup = (encoding[k] for k in ("retained", "residual", "determinant"))
    index, dictionary = {}, {}
    for row, ref in rows.items():
        compact = tuple(row[i] for i in keys)
        verify(compact not in index, "Count support merged two independent source rows")
        index[compact] = ref
        selector = tuple(row[i] for i in lookup)
        value = tuple(row[i] for i in residual)
        previous, n = dictionary.get(selector, (value,0))
        verify(value == previous, "A count decoder is not functional on the original operand")
        dictionary[selector] = (value,n+1)
    if bound_decoder is not None:
        verify(bound_decoder == dictionary, "Rebound decoder lost a current value or support multiplicity")
    positions = keys+residual
    rebuilt = {}
    for compact, ref in index.items():
        selector = tuple(compact[keys.index(i)] for i in lookup)
        expanded = compact + dictionary[selector][0]
        rebuilt[tuple(expanded[positions.index(i)] for i in range(len(positions)))] = ref
    verify(rebuilt == rows, "Count projection cannot recover the original support")
    indexed = sorted(index.items(), key=key) if encoding["indexed"] else None
    entries = sorted(([selector,value,n] for selector,(value,n) in dictionary.items()), key=key)
    return semantic_digest(["count-support-state-v2", classes, indexed, entries])


def count_delivery(current, prior=None):
    """Derive proof dependencies from whole relations independently of the generated buckets."""
    domain = current["domain"]
    before = {} if prior is None else prior["domain"]
    old = {} if prior is None else prior["rows"]
    new = current["rows"]
    edited = {tuple(row[i] for i in current["groups"]) for row in old.keys() | new.keys()
              if old.get(row) != new.get(row)}
    common = domain.keys() & before.keys()
    replaced = {g for g in common if domain[g] != before[g]}
    changed = {name:prior is not None and current["completion"][name] != prior["completion"][name]
               for name in ("input","domain")}
    carried = set() if changed["input"] else common - replaced - edited
    verify(all(current["outputs"][g] == prior["outputs"][g] for g in carried),
           "Unchanged count group lost its original proof")
    return dict(domain_inserted=len(domain.keys()-before.keys()),domain_removed=len(before.keys()-domain.keys()),
                domain_replaced=len(replaced),input_completion_changed=changed["input"],
                domain_completion_changed=changed["domain"],rebuilt=len(domain)-len(carried),carried=len(carried),
                available=current["available"])


def checked_count_snapshot(info, *, required_version=0):
    update, layout, scope = info["count_update"], info["layout"], info["scope"]
    source_order = update["source_sequence"]
    version = update["evidence_version"]
    dependency = update.get("count_dependency_version", 0)
    verify(type(dependency) is int and dependency in (0,1,2) and dependency >= required_version,
           "Grouped count changed its dependency contract")
    instance = None
    prefix = ["count-distinct-input-v1"]
    if dependency:
        instance = update["instance"]
        verify(version >= 3 and instance == (info.get("count_query") or {}).get("ref") and
               (instance is not None or update["change"] is None),
               "Grouped count borrowed a state from another logical request")
        previous = update.get("before_operation")
        verify(previous is None or (update["change"] is not None and isinstance(previous, str) and
               re.fullmatch("[a-f0-9]{64}", previous)), "Grouped count has an invalid predecessor address")
        if instance is not None:
            checked_count_request(info)
        prefix = ["count-distinct-input-v2", instance]
    verify(type(version) is int and version in (1,2,3,4) and
           type(update["cutoff"]) is int and update["purpose"] in ("observation", "prediction") and
           [ref for ref, _ in source_order] == sorted(set(info["sources"])) and
           all(type(position) is int and position < update["cutoff"] for _, position in source_order),
           "Grouped count crossed its evidence cutoff or purpose")
    inputs, output = info["inputs"], info["output"]
    projection, distinct = layout["groups"], layout["distinct"]
    headers = [table["columns"] for table in inputs]
    width = len(headers[0])
    verify(all(len(set(order)) == len(order) and all(type(i) is int and 0 <= i < width for i in order)
               for order in (projection, distinct)) and
           [headers[0][i] for i in projection] == headers[1] and
           output["columns"] == headers[1] + [["Integer", "timeless"]] and
           (version >= 2 or update["omitted"]) and
           update["omitted"] == [i for i in range(width) if i not in projection and i not in distinct],
           "Grouped count changed its ordered projection")
    if version >= 2:
        checked_count_method(info)
    synthesis = update.get("count_synthesis_version",0)
    if dependency == 2:
        verify(synthesis == 2 and version >= 3, "Grouped count omitted decoder search or source binding")
    if synthesis == 2:
        roles = {t["role"] for t in inputs}
        role = "prediction" if "prediction" in roles else "input" if "input" in roles else "observation"
        verify(roles <= {"prediction","input","observation"} and output["role"] == role and
               all(t[k] is True for t in [*inputs,output] for k in ("enumerated","domain_complete","witnesses_complete")),
               "Grouped count changed roles or retained a partial operand")

    def witness(kind, parents, detail):
        return "witness-" + semantic_digest(dict(kind=kind, parents=sorted(set(parents)), detail=detail,
                                                  event_reads=[], scope=scope))

    def rows(table):
        result = {tuple(row["values"]):row for row in table["rows"]}
        verify(table["scope"] == scope and table["closed"] is True and table["completion_ref"] and
               type(table["completion_valid"]) is bool and
               len(result) == len(table["rows"]) and all(len(row) == len(table["columns"]) for row in result) and
               all(r["witness"] and type(r["valid"]) is bool for r in result.values()),
               "Grouped count lost its closed relation operands")
        return result

    input_rows, domain_rows, result_rows = (rows(t) for t in [*inputs, output])
    input_complete, domain_complete = (t["completion_ref"] for t in inputs)
    verify(update["completion"] == dict(input=input_complete, domain=domain_complete) and
           output["completion_ref"] == witness("count_distinct_complete", [input_complete, domain_complete], layout) and
           all(t["completion_valid"] is True for t in inputs) and
           all(r["valid"] is True for r in [*input_rows.values(), *domain_rows.values()]),
           "Grouped count substituted an incomplete input or completion proof")
    grouped = defaultdict(lambda: defaultdict(list))
    for row, proof in input_rows.items():
        group, value = (tuple(row[i] for i in order) for order in (projection, distinct))
        verify(group in domain_rows, "Grouped count escaped its group domain")
        grouped[group][value].append(proof)
    if version >= 3:
        classes = sorted(([group, sorted(([value, sorted(r["witness"] for r in alternatives)]
                                          for value, alternatives in members.items()), key=key)]
                          for group, members in grouped.items()), key=key)
        retained = (sorted(([row, proof["witness"]] for row, proof in input_rows.items()), key=key)
                    if info["count_method"]["state"] == "row_witnesses" else None)
        if info["count_method"]["state"] == "keyed_witnesses":
            expected_digest = reconstructed_count_state({r:p["witness"] for r,p in input_rows.items()},
                                                        classes, info["count_method"]["encoding"])
        else:
            expected_digest = semantic_digest(["count-support-state-v1", classes, retained])
        verify(update["state_digest"] == expected_digest,
               "Grouped count stored a different set of effective row witnesses")
    verify(result_rows.keys() == {g + (len(grouped.get(g, ())),) for g in domain_rows},
           "Grouped count differs from the full live input projection")
    for group, proof in domain_rows.items():
        classes = grouped.get(group, {})
        count = len(classes)
        parents = [proof["witness"], input_complete]
        contributing = set(proof["sources"]) | set(inputs[0]["completion_sources"])
        for value, alternatives in classes.items():
            parents.append(witness("distinct_member", [r["witness"] for r in alternatives], [group, value]))
            contributing.update(ref for r in alternatives for ref in r["sources"])
        result = result_rows[group + (count,)]
        verify(result["witness"] == witness("distinct_count", parents, [group, count]) and
               set(result["sources"]) == (contributing if result["valid"] else set()),
               "Grouped count lost an effective row or proof alternative")
    complete_sources = set(inputs[0]["completion_sources"]) | set(inputs[1]["completion_sources"])
    verify(set(output["completion_sources"]) == (complete_sources if output["completion_valid"] else set()),
           "Grouped count changed the source of the completion proof")
    referenced = {ref for table in [*inputs, output]
                  for refs in [table["completion_sources"], *(r["sources"] for r in table["rows"])] for ref in refs}
    verify(referenced == set(info["sources"]) and
           update["snapshot"] == semantic_digest([*prefix, scope, update["cutoff"],
                                                  update["purpose"], layout, inputs]),
           "Grouped count changed its sealed operand snapshot or read sources")
    contract = (dependency, instance, scope, update["cutoff"], update["purpose"], layout, headers, [t["role"] for t in inputs])
    if synthesis:
        contract += (info["count_method"]["program"]["ref"],)
    result = dict(contract=contract, rows={r:p["witness"] for r,p in input_rows.items()},
                  values={(g,v) for g,classes in grouped.items() for v in classes}, completion=update["completion"])
    if synthesis == 2:
        result.update(groups=projection,domain={r:p["witness"] for r,p in domain_rows.items()},
                      outputs={r[:-1]:p["witness"] for r,p in result_rows.items()},
                      available=output["completion_valid"] and all(row["valid"] for row in result_rows.values()),
                      output_snapshot=update.get("output_snapshot"))
        if update["change"] is None:
            verify(key(update["delivery"]) == key(count_delivery(result)), "Initial count reused an unproven group")
    return result


def checked_count_changes(update, backend, snapshots):
    change = update["change"]
    prior_ref = update["before_snapshot"]
    if change is None:
        verify(backend == "finite" and prior_ref is None and update["before_completion"] is None,
               "A full grouped count claimed an incremental predecessor")
        if update.get("count_synthesis_version") == 2 and not update["delivery"]["available"]:
            return "withdrawn_output"
        return "initialized"
    fields = {"inserted", "removed", "replacements", "appeared", "disappeared", "inspected"}
    verify(backend == "grouped_row_support" and set(change) == fields and
           all(type(value) is int and value >= 0 for value in change.values()) and update["before_completion"],
           "Grouped count did not declare a valid row change")
    prior = snapshots.get(prior_ref)
    if prior is None:
        return "pending_prior_snapshot"
    current = snapshots[update["snapshot"]]
    verify(prior["contract"] == current["contract"] and prior["completion"] == update["before_completion"],
           "Grouped count reused a foreign scope or incomplete predecessor")
    old, new = prior["rows"], current["rows"]
    expected = dict(inserted=len(new.keys()-old.keys()), removed=len(old.keys()-new.keys()),
                    replacements=sum(old[row] != new[row] for row in old.keys() & new.keys()),
                    appeared=len(current["values"]-prior["values"]), disappeared=len(prior["values"]-current["values"]),
                    inspected=len(old)+len(new))
    verify(change == expected, "Grouped count confused a row edit, proof replacement or support zero crossing")
    if update.get("count_synthesis_version") == 2:
        verify(prior.get("available") is True and key(update["delivery"]) == key(count_delivery(current,prior)),
               "Count update changed a domain edit, completion change or reusable group")
        if update.get("before_operation") and update["evidence_version"] == 4:
            transition = update["output_transition"]
            changed = prior["output_snapshot"] is not None and current["output_snapshot"] != prior["output_snapshot"]
            verify((transition is not None) == changed and (not changed or
                   (transition["operation"] == update["before_operation"] and transition["before"] == prior["output_snapshot"])),
                   "Count delivery omitted its output change or borrowed another operation")
        if not current["available"]:
            return "withdrawn_output"
    if update.get("count_dependency_version") and prior_ref == update["snapshot"]:
        return "verified_unchanged"
    return "recomputed"


def checked_count_output(info):
    update, output, query = info["count_update"], info["output"], info.get("count_query")
    verify(query and query["range"] == [None] * len(output["columns"]) and
           output["witnesses_complete"] is True and output["completion_valid"] is True and
           all(row["valid"] is True for row in output["rows"]) and
           "output_snapshot" in update and "output_transition" in update,
           "Count output transition requires the original whole typed result and current proofs")
    snapshot = semantic_digest(["count-distinct-output-v1", query["ref"], output])
    verify(snapshot == update["output_snapshot"], "Count output snapshot digest differs")
    transition = update["output_transition"]
    if transition is not None:
        verify(update["change"] is not None and update["before_snapshot"] and
               set(transition) == {"operation", "before", "edits"} and
               re.fullmatch(r"[0-9a-f]{64}", transition["operation"]) and
               re.fullmatch(r"[0-9a-f]{64}", transition["before"]) and transition["before"] != snapshot,
               "Count output lost its original transition predecessor")
    return dict(node=query["ref"], snapshot=snapshot, transition=transition,
                input=update["snapshot"], before_input=update["before_snapshot"], completion=output["completion_ref"],
                rows={tuple(row["values"]): row["witness"] for row in output["rows"]})


def checked_count_output_change(current, outputs, operations):
    transition = current["transition"]
    previous = outputs.get(transition["operation"])
    if previous is None:
        verify(transition["operation"] not in operations, "Count output predecessor is a different operation")
        return "pending_output_predecessor"
    verify(previous["node"] == current["node"] and previous["capture_cutoff"] == current["capture_cutoff"] and
           previous["snapshot"] == transition["before"] and previous["input"] == current["before_input"],
           "Count output predecessor has a different typed node, cutoff, or snapshot")
    if not previous["readable"]:
        return "pending_output_predecessor"
    old, new = previous["rows"], current["rows"]
    expected = dict(removed=sorted(([row, old[row]] for row in old.keys()-new.keys()), key=key),
                    inserted=sorted(([row, new[row]] for row in new.keys()-old.keys()), key=key),
                    replaced=sorted(([row, old[row], new[row]] for row in old.keys() & new.keys()
                                     if old[row] != new[row]), key=key),
                    completion=dict(before=previous["completion"], after=current["completion"]))
    verify(key(expected) == key(transition["edits"]), "Count output changed a row, proof replacement, or completion edit")
    return "recomputed_output_transition"


def count_projection_program(parent, count_sort, project_sort, constant, order, support_keys):
    def nominal(name):
        return "prog_" + semantic_digest(["count-projection-v1", name, count_sort, count_sort,
                                          project_sort, constant, order])

    def arg(i):
        return dict(kind="Param", index=i)

    def call(name, *args):
        return dict(kind="Call", operator=name, args=args)

    scoped = support_keys is not None
    context = nominal("evaluation")
    select = dict(parameters=[count_sort,count_sort,nominal("count-edits"),context], result=nominal("selection"),
                  body=call("apply_select_edits",arg(0),arg(1),call("filter_count_edits",arg(2)),arg(3)))
    params = [project_sort,count_sort,nominal("selected-edits"),context]
    if scoped:
        params.append(nominal(["projection-support",support_keys]))
        transform = call("aggregate_project_edits",arg(3),arg(4),arg(2))
    else:
        transform = call("project_selected_edits",arg(2))
    project = dict(parameters=params, result=nominal("projection"),
                   body=call("apply_project_edits",arg(0),arg(1),transform,arg(3)))
    program = dict(version="count-projection-v2" if scoped else "count-projection-v1",
                   parent_method=parent, select=select, project=project)
    if scoped:
        program["support_keys"] = support_keys
    return program


def checked_count_projection(info, cutoff, original, sequence):
    delta, order, output = info["count_delta"], info["layout"]["columns"], info["output"]
    parent = delta["parent"]
    selected, = info["inputs"]
    previous, current = parent["before"], parent["current"]
    verify(delta["version"]==1 and info["backend"]=="count_projection_delta" and previous!=current and
           all(re.fullmatch("[a-f0-9]{64}", ref) for ref in (previous,current)), "Invalid projected count inputs")
    results, snapshots, bodies = {}, {}, {}
    for ref in (previous,current):
        source, before = original(ref)
        verify(before==cutoff and source["scope"]==info["scope"] and public_read_set(source["sources"],cutoff,sequence),
               "Projected count was not available under the original cutoff")
        bodies[ref] = source
        snapshots[source["count_update"]["snapshot"]] = checked_count_snapshot(source,required_version=1)
        results[ref] = dict(checked_count_output(source),capture_cutoff=cutoff,readable=True)
    body = bodies[current]
    verify(body["count_update"]["before_operation"]==previous and results[current]["node"]==parent["node"] and
           results[current]["transition"] and results[current]["transition"]["operation"]==previous,
           "Projected count lost its actual preceding query")
    checked_count_changes(body["count_update"],body["backend"],snapshots)
    checked_count_output_change(results[current],results,set(results))
    node, request = checked_count_request(body)
    predicate, scope = delta["predicate"], info["scope"]
    constant, columns = predicate["value"], body["output"]["columns"]
    width = len(columns)-1
    verify(request["purpose"]=="observation" and scope[-1]=="before" and predicate["left"]==width and
           type(constant) is int and predicate.get("right") is None and len(set(order))==len(order) and
           all(type(i) is int and 0<=i<width for i in order), "Projected count changed its typed comparison")

    def sort(header):
        return "rel_"+semantic_digest(dict(kind="relation",version="relation-columns-v1",columns=header))

    def operator(name, layout, result):
        return "op_"+semantic_digest(["operator-v1",[sort(columns)],result,[0],"relation-operators-v1",
                                      dict(kind=name,layout=layout)])

    projected = [columns[i] for i in order]
    filtering = operator("SelectEqual", predicate, sort(columns))
    projection = operator("Project", info["layout"], sort(projected))
    verify(node["output"]==sort(columns) and request["program"]==f"({projection} ({filtering} {node['term']}))" and
           request["range"]==[None]*len(order), "Projected count escaped its whole observed request")
    before = [row for row in results[previous]["rows"] if row[-1]==constant]
    proof = derived_count_keys(before,width,order,[],identity_only=True) if len(order)<width else None
    verify(key(delta["key"])==key(proof), "Projected count concealed a colliding support")
    method = count_projection_program(body["count_method"]["program"]["ref"],sort(columns),sort(projected),
                                      constant,order,None if proof is None else proof["selected"])
    verify(key(method)==key(delta["program"]) and delta["ref"]==semantic_digest(method),
           "Projection used a different support update program")

    def witness(kind, parents, detail):
        return "witness-"+semantic_digest(dict(kind=kind,parents=sorted(set(parents)),detail=detail,event_reads=[],scope=scope))

    group = defaultdict(list)
    rows = [r for r in body["output"]["rows"] if r["values"][-1]==constant]
    for r in rows:
        group[tuple(r["values"][i] for i in order)].append(r)
    expected = {}
    for values, proofs in group.items():
        refs = {p["witness"] for p in proofs}
        ref = next(iter(refs)) if len(refs)==1 else witness("or",refs,None)
        expected[values] = (ref, sorted({r for p in proofs for r in p["sources"]}))
    complete = witness("SelectEqual_complete",[results[current]["completion"]],predicate)
    verify(selected["columns"]==columns and output["columns"]==projected and
           sorted(rows,key=key)==sorted(selected["rows"],key=key) and selected["completion_ref"]==complete and
           output["completion_ref"]==witness("Project_complete",[complete],info["layout"]) and
           all(t["scope"]==scope and t["completion_sources"]==body["output"]["completion_sources"] and
               all(t[k] is True for k in ("enumerated","domain_complete","witnesses_complete","completion_valid"))
               for t in (selected,output)) and len(expected)==len(output["rows"]) and
           {tuple(r["values"]):(r["witness"],r["sources"]) for r in output["rows"] if r["valid"] is True}==expected,
           "Projected count omitted contributors or retained a withdrawn proof")


def checked_count_request(info):
    node = info["count_query"]
    request = node["request"]
    identity = [request[k] for k in ("scope", "cutoff", "binding", "slots", "purpose", "program", "range")]
    verify(request["scope"] == info["scope"] and type(request["cutoff"]) is int and
           request["purpose"] in ("prediction", "observation") and request["ref"] == semantic_digest(identity) and
           len(node["inputs"]) == 2 and node["term"].startswith("(" + node["operator"] + " ") and
           node["ref"] == semantic_digest([request["ref"], node["term"], node["range"], node["inputs"], node["output"]]),
           "CountDistinct changed its typed node or original request")
    scope = info.get("count_update") or info.get("count_method") or {}
    if "cutoff" in scope:
        verify(request["cutoff"] == scope["cutoff"] and request["purpose"] == scope["purpose"],
               "CountDistinct changed its computation cutoff or purpose")
    return node, request


def checked_count_read(link, info, before, purpose, program, signature, operators, definitions, *, joint_roles=None,
                       joint_width=None):
    from tests.bench.v14_numeric_process import unpack_term

    node, request = checked_count_request(info)
    slots = ["SceneBefore"] * max(1, joint_roles or 0)
    binding = ["before-roles", joint_roles] if joint_roles else 0
    if joint_roles is not None:
        verify(info["scope"] == ["visible-frame",before,"components-exact","joint-output","before"] and
               request["cutoff"] == 1 and key(info["count_update"]["source_sequence"]) == key([[before, 0]]) and
               info["count_update"].get("count_synthesis_version") == 2 and len(request["range"]) == joint_width,
               "Joint count changed its public input, cutoff, or output range")
    if info.get("count_update",{}).get("count_synthesis_version") == 2:
        output = info["output"]
        whole = all(part is None for part in node["range"])
        verify(len(request["scope"]) == 5 and request["scope"][:3] == ["visible-frame",before,"components-exact"] and
               (purpose != "observation" or output["role"] == "observation") and
               key(request["binding"]) == key(binding) and len(node["range"]) == len(output["columns"]) and
               info["count_update"]["evidence_version"] == (4 if whole else 3) and
               info["count_update"]["delivery"]["available"] is True and output["completion_valid"] is True and
               all(row["valid"] is True for row in output["rows"]),
               "Count read retained a withdrawn proof or used a different scene binding")
    op = operators.get(node["operator"], {})
    descriptor = op.get("descriptor", {})
    columns = {sort["id"]:sort["descriptor"]["columns"] for sort in signature["sorts"]
               if (sort.get("descriptor") or {}).get("kind") == "relation"}
    verify(link["request"] == request["ref"] and link["node"] == node["ref"] and request["program"] == program and
           request["scope"][1] == before and request["scope"][-1] == "before" and request["purpose"] == purpose and
           request["slots"] == slots and key(request["binding"]) == key(binding) and
           all(part is None for part in request["range"]) and
           set(info["sources"]) == {before} and descriptor.get("kind") == "CountDistinct" and
           descriptor.get("layout") == info["layout"] and op.get("inputs") == node["inputs"] and
           op.get("output") == node["output"] and
           [table["columns"] for table in info["inputs"]] == [columns.get(sort) for sort in node["inputs"]] and
           info["output"]["columns"] == columns.get(node["output"]) and
           unpack_term(node["term"], definitions) in unpack_term(program, definitions),
           "Frozen count read does not belong to this original typed consumer")


def count_operand_patterns(descriptor, widths, pattern):
    """Infer the ranges of a streamed relation from its outer consumer."""
    kind, layout = descriptor["kind"], descriptor["layout"]
    ranges = [[None]*w for w in widths]
    def bind(i,j,value):
        if ranges[i][j] is None:
            ranges[i][j] = value
    if kind in ("Project","Rename"):
        for column,value in zip(layout["columns"],pattern,strict=True):
            bind(0,column,value)
    elif kind == "SelectEqual":
        ranges[0] = list(pattern)
        if layout.get("right") is None:
            ranges[0][layout["left"]] = layout["value"]
    elif kind == "Join":
        for index,value in zip(layout["output"],pattern,strict=True):
            side = int(index >= widths[0])
            bind(side,index-side*widths[0],value)
        for left,right in layout["shared"]:
            bind(0,left,ranges[1][right])
            bind(1,right,ranges[0][left])
    elif kind == "ExpectedRows" and layout.get("version") == 1:
        columns = [(i,j) for i,width in enumerate(widths) for j in range(width)]
        for term,value in zip(layout["head"],pattern,strict=True):
            if term["kind"] == "Param":
                bind(*columns[term["index"]],value)
    return ranges


def required_count_terms(entry, operators, definitions, signature, *, kind="CountDistinct", slot=0):
    """Expand only used definitions, preserving the consumer's bound scene slot."""
    from tests.bench.v16_relation_evidence import term_text

    def expand(node, params):
        if node["kind"] == "Param":
            return params[node["index"]]
        name = node["operator"]
        args = [expand(arg, params) for arg in node["args"]]
        if name in definitions:
            return expand(definitions[name]["body"], args)
        return dict(kind="Call", operator=name, args=args)

    terms = {}
    if any((op.get("descriptor") or {}).get("kind") == kind for op in operators.values()):
        widths = {s["id"]:len(s["descriptor"]["columns"]) for s in signature["sorts"]
                  if (s.get("descriptor") or {}).get("kind") == "relation"}
        root = expand(entry["definition"]["body"], [dict(kind="Param", index=0)])
        pending = [(root,[None]*widths[operators[root["operator"]]["output"]])]
        while pending:
            node, pattern = pending.pop()
            op = operators[node["operator"]]
            desc = op["descriptor"]
            if desc["kind"] == "Atom":
                continue
            if desc["kind"] == kind:
                term = term_text(node, [f"${slot}"])
                terms.setdefault(term,dict(operands=node["args"],whole=key([None]*len(pattern)),ranges=set()))
                terms[term]["ranges"].add(key(pattern))
                if kind == "Join":
                    terms[term]["layout"] = desc["layout"]
            ranges = count_operand_patterns(desc,[widths[name] for name in op["inputs"]],pattern)
            pending.extend(zip(node["args"],ranges,strict=True))
    return terms


def checked_count_operands(terms, links, operation, operators, definitions, tables):
    from tests.bench.v14_numeric_process import unpack_term
    from tests.bench.v16_relation_evidence import guard_operand_rows

    found = defaultdict(set)
    scoped = True
    for link in links:
        info = operation(link)
        term = unpack_term(info["count_query"]["term"], definitions)
        verify(term in terms, "CountDistinct read is outside the executed definition")
        found[term].add(key(info["count_query"]["range"]))
        scoped &= info["count_update"].get("count_synthesis_version") == 2
        for expr, operand in zip(terms[term]["operands"], info["inputs"], strict=True):
            replay = guard_operand_rows(expr, [None], operators, definitions, tables)
            verify(set(replay) == {tuple(row["values"]) for row in operand["rows"]},
                   "CountDistinct substituted another operand under an unchanged consumer")
    verify(found.keys() == terms.keys(), "CountDistinct consumer is missing a required read")
    if scoped:
        verify(all(found[t] == {terms[t]["whole"]} for t in terms) or
               all(found[t] == terms[t]["ranges"] for t in terms),
               "CountDistinct substituted a different range for its original consumer")


def count_guard_tables(grouping, tables, domain, interpretation=None):
    # The independent flood fill visits arbitrary components first. Recreate
    # the public row-major component names before comparing the typed rows.
    parts = grouping[1]
    order = sorted(range(len(parts)), key=lambda i:min((y, x) for x, y in parts[i][1]))
    names = {index:f"role-{rank}" for rank, index in enumerate(order, 1)}
    names[len(parts)] = "count-domain-" + domain if domain is not None else f"role-{len(parts)+1}"
    if interpretation is not None:
        names[len(parts)] = "group-" + semantic_digest(interpretation)
    def typed(name, i, value):
        if i == 1 and name.startswith(("color-", "member-color-", "member-contact-")):
            return value
        if isinstance(value, str) and value.startswith("member-"):
            return value
        return names[value]
    return {name:{tuple(typed(name, i, value)
                        for i, value in enumerate(row)) for row in rows} for name, rows in tables.items()}


def count_operation_reader(public, before, dependency):
    checked = set()

    @lru_cache(maxsize=4)
    def original(ref):
        raw, _ = read_public_file(public, Path("learning/operations")/(ref+".json"))
        packet = json.loads(raw)
        verify(sha256(raw).hexdigest() == ref and packet["family"] == "relations" and
               packet["operation"] == "CountDistinct" and packet["cutoff"] == before and "body" in packet,
               "Frozen count read lost its original operation receipt")
        info = packet["body"]
        checked_count_snapshot(info, required_version=dependency)
        return info

    def operation(link):
        ref = link["operation"]
        verify(isinstance(ref,str) and re.fullmatch(r"[a-f0-9]{64}",ref), "Invalid original count operation reference")
        cursor = ref
        while dependency and cursor not in checked:
            body = original(cursor)
            update = body["count_update"]
            previous = update.get("before_operation")
            snapshots, outputs = {}, {}
            if update["change"] is not None:
                verify(previous is not None, "Frozen count update lost its predecessor operation")
                parent = original(previous)
                old = parent["count_update"]
                verify(old["snapshot"] == update["before_snapshot"] and old["instance"] == update["instance"],
                       "Frozen count update changed its exact preceding instance")
                snapshots[old["snapshot"]] = checked_count_snapshot(parent, required_version=dependency)
                snapshots[update["snapshot"]] = checked_count_snapshot(body, required_version=dependency)
            checked_count_changes(update, body["backend"], snapshots)
            if update["evidence_version"] == 4:
                current = dict(checked_count_output(body), capture_cutoff=before, readable=True)
                if current["transition"] is not None:
                    verify(previous and current["transition"]["operation"] == previous,
                           "Frozen count input and output updates refer to different predecessors")
                    outputs[previous] = dict(checked_count_output(parent), capture_cutoff=before, readable=True)
                    checked_count_output_change(current, outputs, set(outputs))
            checked.add(cursor)
            if previous is None:
                break
            cursor = previous
        return original(ref)

    return operation


def relation_packet(public, guards, certificate):
    verify(isinstance(certificate, str) and re.fullmatch(r"[a-f0-9]{64}", certificate),
           "Invalid relation certificate")
    if certificate not in guards:
        raw, _ = read_public_file(public, Path("publication/constructed") / (certificate+".json"))
        packet = json.loads(raw)
        verify(semantic_digest(packet["certificate"]) == packet["certificate_sha256"] == certificate,
               "Relation certificate changed")
        guards[certificate] = packet
    return guards[certificate]


def checked_relation_receipts(public, decision):
    """Verify the reads of rejected candidates as well as the dispatched one."""
    guards = {}
    for offer in decision.get("candidates", ()):
        for call in offer.get("relation_reads", ()):
            predicate = call["predicate"] if call["kind"] == "effect_port" else call
            packet = relation_packet(public, guards, predicate["certificate_sha256"])
            definitions = [row["entry"]["stable_id"] for row in packet["certificate"]["candidates"]]
            verify(predicate["kind"] == "relation_predicate" and predicate["definition_ids"] == definitions,
                   "Candidate differs from its original relation proof")
    for claim in decision.get("effect_declarations", ()):
        for call in claim.get("relation_reads") or ():
            if call.get("certificate") is None:
                continue
            packet = relation_packet(public, guards, call["certificate"])
            verify(any(row["entry"]["stable_id"] == call["definition"]
                       for row in packet["certificate"]["candidates"]),
                   "Claim refers to an unrelated relation proof")
    return guards


def checked_count_consumers(public, decision, check, prediction, event, prior, *, on_distinction=None, on_joins=None):
    from tests.bench.v18_join_consumers import checked_guard_joins, fold_reader, guard_program, join_consumption, operation_reader
    from scripts.v14_public_validation import QUANTITY_OUTPUT_ATOMS, open_effect_registry, read_open_effect_value, typed_output_read_scopes
    from tests.bench.v14_construction_process import components
    from tests.bench.v16_relation_evidence import component_relations, guard_method_replay
    from tests.bench.v18_joint_count_consumers import checked_joint_counts

    guards = checked_relation_receipts(public, decision) if count_dependency_version(public, "relation_receipt_version") else {}
    dependency = count_dependency_version(public)
    joins = count_dependency_version(public, "join_dependency_version")
    joint = count_dependency_version(public, "joint_count_reads_version")
    verify(not joint or dependency == 2, "Joint counts require the current count dependency contract")
    verify(not joins or dependency, "Join readers need the original guard dependency contract")
    join_reads, folds = set(), set()
    read_fold = fold_reader(public,event) if joins == 2 else None
    read_join = operation_reader(public, event["before_ref"]) if joins else None
    read_counts, adopted_counts = set(), set()
    distinctions = {}
    adopted = {proof["query_ref"] for proof in decision.get("adopted_proofs", ()) if proof.get("kind") == "effect"}
    settled = {row["query_ref"]:row["status"] for row in check.get("effect_query_checks", ())}
    before = event["before_ref"]
    values = prediction.get("predicted_values", {})
    operation = count_operation_reader(public, before, dependency)

    def uses_count(signature):
        return any((op.get("descriptor") or {}).get("kind") == "CountDistinct" for op in signature["operators"])

    def reader(consumer, address, info):
        # The same operation may supply several definitions or guard ports.
        # Keep their complete read identities until adoption is known.
        read = (consumer,address)
        if dependency and on_distinction is not None:
            update, method = info["count_update"],info["count_method"]
            derived = update.get("derivation",{})
            # checked_count_method has replayed both collisions on this input
            # and verified the executed program. The fixed finite certificate
            # and candidates rejected by the size test contribute no use.
            if (update.get("count_synthesis_version") in (1,2) and derived["status"] == "lossless"
                    and method["state"] == "keyed_witnesses"):
                from tests.bench.v18_query_costs import decoder_choice

                for stage in ("identity","decoder"):
                    cover = derived[stage]
                    if cover["status"] == "covered" and cover["requirements"] and cover["deletion"]:
                        choice = decoder_choice(derived) if dependency == 2 and stage == "decoder" else None
                        distinctions[read,stage] = (method["program"]["ref"],cover,choice)
        return read

    def joint_reader(address, info):
        read = reader("joint_output", address, info)
        read_counts.add(read)
        if address[0] in adopted and settled.get(address[0]) == "supported":
            adopted_counts.add(read)

    checked_joint_counts(public if joint else False, decision.get("effect_declarations", ()),
                         prediction, event, prior, operation=operation, on_read=joint_reader)
    for query in decision.get("effect_declarations", ()):
        output = query.get("output_count_reads", ())
        relations = query.get("relation_reads") or ()
        guard_rows = [row for row in relations if isinstance(row, dict) and
                      (row.get("count_reads") or row.get("join_reads") or
                       dependency and row.get("truth") in ("proven", "disproven"))]
        expression = query.get("expression") or {}
        plan_head = (query.get("output_reads") or [{}])[0]
        expected = {}
        cache = {"previous_action":prior.get("action_input", {}).get("id")}
        if (dependency and query.get("holds") is True and query.get("joint_prediction") is None and
                isinstance(expression, dict) and expression.get("kind") == "typed_before_rows" and
                expression["definition"]["stable_id"] == plan_head.get("definition") and uses_count(expression["signature"])):
            expected = required_count_terms(expression["definition"], *open_effect_registry(expression, cache),
                                            expression["signature"])
        verify(not expected or output, "Typed output omitted all its CountDistinct reads")
        if not output and not guard_rows:
            continue
        ref = query["query_ref"]
        forecast = values.get("claim-"+ref, {})
        verify(query["before_ref"] == before and query["action"] == event["action"] and
               forecast.get("output_count_reads", ()) == output and list(forecast.get("relation_reads", ())) == list(relations),
               "CountDistinct read changed between the forecast and dispatch")
        links = []
        if output:
            numeric = query.get("numeric_scope")
            verify(query["holds"] is True and query.get("joint_prediction") is None and
                   query["value"] == read_open_effect_value(expression,query["operand"],prior["frame"][-1],cache,
                                                            numeric_scope=values.get("numeric-scope-"+numeric) if numeric else None),
                   "Frozen count output was not used by the selected typed prediction")
            plan = typed_output_read_scopes(query,prior,cache)
            verify(query["output_reads"] == forecast.get("output_reads") == plan,
                   "CountDistinct output lost its original frozen read plan")
            operators, definitions = open_effect_registry(expression,cache)
            if dependency:
                checked_count_operands(expected, output, operation, operators, definitions, cache["selected_relation_tables"])
            for link in output:
                verify({k:link[k] for k in ("definition","scope")} == plan[0],
                       "CountDistinct output changed the actual definition reader")
                info = operation(link)
                if info["count_update"].get("count_synthesis_version") == 2:
                    view = QUANTITY_OUTPUT_ATOMS.get(expression.get("family"),"open-role-pair")
                    verify(info["scope"][3] == view, "Typed count output changed the bound role")
                checked_count_read(link,info,before,"prediction",expression["row_program"],
                                   expression["signature"],operators,definitions)
                links.append(reader("output",(ref,link["definition"],link["scope"],link["operation"]),info))
        for row in guard_rows:
            certificate = row["certificate"]
            packet = relation_packet(public, guards, certificate)
            verify(joins or not (row.get("join_reads") or row.get("guard_program")), "Unversioned guard join read")
            if not joins and not row.get("count_reads") and not uses_count(packet["signature"]):
                continue
            candidate = next((item for item in packet["certificate"]["candidates"] if item["entry"]["stable_id"] == row["definition"]), None)
            verify(candidate is not None, "CountDistinct guard definition is not in its published certificate")
            program, operators, definitions = guard_program(row,packet,candidate,version=joins)
            if read_fold and row.get("guard_program"):
                publication, position = read_fold(packet,candidate,row["guard_program"])
                folds.add((ref,certificate,row.get("port"),publication,position))
            if dependency:
                terms = required_count_terms(candidate["entry"], operators, definitions, packet["signature"])
                join_terms = required_count_terms(candidate["entry"], operators, definitions, packet["signature"],
                                                  kind="Join") if joins else {}
                if not terms and not row.get("count_reads") and not join_terms and not row.get("join_reads"):
                    continue
                connectivity = candidate["connectivity"]
                domain = packet["certificate"].get("count_domain")
                frame = prior["frame"][-1]
                grouping = components(frame, domain is None and connectivity == 8)
                subject, tables = component_relations(frame, grouping, connectivity, dict(row, before=before), domain)
                verify(subject is not None, "CountDistinct guard has no readable subject")
                bound = count_guard_tables(grouping, tables, domain, row.get("grouping"))
                checked_count_operands(terms, row.get("count_reads", ()), operation, operators, definitions, bound)
                identity = sorted(row["support"])
                if row.get("grouping") is not None:
                    identity = dict(support=identity, grouping=row["grouping"])
                view = ("color-support-" + semantic_digest(identity) if domain is None else
                        "count-domain-" + semantic_digest([domain, sorted((sorted(m) for m in row["members"]), key=key)]))
                verify(all(operation(link)["scope"] == ["visible-frame",before,"components-exact",view,"before"]
                           for link in row.get("count_reads", ())), "CountDistinct guard changed its bound role")
                if joins:
                    selected = row.get("join_reads", ())
                    checked_guard_joins(selected,join_terms,operators,definitions,bound,view,before,
                                        program,read_join)
                    join_reads.update((ref,row["definition"],certificate,row.get("port"),link["term"],
                                       link["kind"],link["operation"]) for link in selected)
            verify(row["truth"] in ("proven","disproven") and
                   guard_method_replay(packet,candidate,prior["frame"][-1],row,components) == row["truth"],
                   "CountDistinct guard lost its original bound query")
            for link in row.get("count_reads", ()):
                info = operation(link)
                checked_count_read(link,info,before,"observation",program,
                                   packet["signature"],operators,definitions)
                links.append(reader("guard",(ref,row["definition"],certificate,row.get("port"),link["operation"]),info))
        read_counts.update(links)
        if ref in adopted and settled.get(ref) == "supported":
            adopted_counts.update(links)
    for (read,stage),(method,cover,choice) in distinctions.items():
        consumer,address = read
        on_distinction(dict(event=event["event_id"],before=before,domain="computation",consumer=consumer,
                            question=address[0],reader=list(address[1:-1]),operation=address[-1],method=method,
                            adopted=read in adopted_counts,cover=cover,stage=stage,
                            **({"decoder_choice": choice} if choice else {})))
    if (join_reads or folds) and on_joins is not None:
        totals, deliveries = join_consumption(join_reads,adopted,settled)
        if folds:
            totals["published_fold_reads"] = len(folds)
            totals["published_fold_adopted"] = sum(row[0] in adopted for row in folds)
        on_joins(totals,deliveries)
    return read_counts, adopted_counts


# A recall receipt is a public association query. Generic dimension comparisons
# may use other domains or definitions, but cannot claim a production axis.
_ORDER_VIEWS = {
    "set": ("support", "pixel", "subset"),
    "attribute": ("satisfier", "location", "extension"),
    "condition": ("satisfier", "public-color", "implies"),
    "object": ("member", "incidence", "submap"),
    "mechanism": ("endpoint", "witnessed-transition", "transition_subset"),
    "time": ("history", "command", "prefix"),
}
_SIGNATURE_FIELDS = {"name", "role", "unit", "version", "comparison"}
_PROGRAM_FIELDS = {"program", "clock", "frame", "phase", "uses"}


def _builtin_order(axis, schema):
    role, unit, comparison = _ORDER_VIEWS[axis]
    version = min(schema, 2) if axis == "mechanism" else 1
    if axis == "time" and schema >= 5:
        version = 2
    if axis == "mechanism" and schema == 1:
        comparison = "simulates"
    return dict(name=axis, role=role, unit=unit, version=version, comparison=comparison)


def _order_definition(value):
    axis = value.get("axis")
    verify(all(isinstance(text, str) and text for text in (axis, value.get("domain"))),
           "Invalid order axis or domain")
    if "definition" not in value:  # Pre-signature public checkpoints.
        return _builtin_order(axis, 1) if axis in _ORDER_VIEWS else None
    d = value["definition"]
    verify(isinstance(d, dict) and set(d) in (_SIGNATURE_FIELDS, _SIGNATURE_FIELDS | _PROGRAM_FIELDS)
           and d["name"] == axis and type(d["version"]) is int and d["version"] > 0
           and all(isinstance(d[k], str) and d[k] for k in ("role", "unit", "comparison")),
           "Invalid order signature")
    if "program" in d:
        uses = d["uses"]
        verify((d["program"] is None or isinstance(d["program"], dict)) and
               all(isinstance(d[k], str) and d[k] for k in ("clock", "frame")) and
               d["phase"] in ("before", "after", "indexed", "final", "recovery") and
               isinstance(uses, list) and uses and
               all(use in ("recall", "experiment", "predict", "verify", "filter", "plan") for use in uses)
               and uses == sorted(set(uses)), "Invalid dimension program or invocation context")
    return d


def _order_within(x, y, op):
    if op == "prefix":
        return y[:len(x)] == x
    if op == "subsequence":
        remaining = iter(y)
        return all(item in remaining for item in x)
    return set(x) <= set(y)


def _partition_order(a, b):
    def assigned(value):
        assignments = {}
        for member in value["known"]:
            pair = json.loads(member)
            verify(isinstance(pair, list) and len(pair) == 2 and key(pair[0]) not in assignments,
                   "Partition must assign one answer to each witnessed input")
            assignments[key(pair[0])] = key(pair[1])
        return assignments

    left, right = assigned(a), assigned(b)
    classes = {}
    for x in left.keys() & right.keys():
        if classes.setdefault(left[x], right[x]) != right[x]:
            return False
    if left.keys() == right.keys() and all(v["possible"] == v["known"] for v in (a, b)):
        return True
    return None


def _simulation_graph(value):
    """Read a closed, typed labelled graph. Endpoint triples cannot supply it."""
    if value.get("known") != value.get("possible") or len(value["known"]) != 1:
        return None
    graph = json.loads(value["known"][0])
    if not (isinstance(graph, dict) and isinstance(graph.get("source"), str) and graph["source"].strip()
            and isinstance(graph.get("states"), list)):
        return None
    nodes, signatures = {}, {}

    def sort(x):
        if isinstance(x, list) and x:
            return tuple(map(sort, x))
        verify(type(x) in (str, int, bool), "Invalid simulation label")
        return type(x)

    def label(role, x):
        shape = sort(x)
        verify(signatures.setdefault(role, shape) == shape, "Changed simulation label type")
        return key(x)

    initial = label("state", graph["initial"])
    for row in graph["states"]:
        identity = label("state", row["id"])
        observation = label("observation", row["observation"])
        if (identity in nodes or type(row["terminal"]) is not bool or not isinstance(row["enabled"], list)
                or not isinstance(row["transitions"], list) or row["terminal"] and row["enabled"]):
            return None
        enabled = {label("action", a) for a in row["enabled"]}
        edges = defaultdict(set)
        for edge in row["transitions"]:
            pair = (label("action", edge["action"]), label("output", edge["output"]))
            edges[pair].add(label("state", edge["next"]))
        if len(enabled) != len(row["enabled"]) or enabled != {a for a, output in edges}:
            return None
        nodes[identity] = ((observation, row["terminal"]), edges)
    if initial not in nodes or any(not targets <= nodes.keys() for _, edges in nodes.values()
                                   for targets in edges.values()):
        return None
    return initial, nodes, signatures


def _simulation_order(a, b):
    try:
        left, right = _simulation_graph(a), _simulation_graph(b)
    except (KeyError, TypeError, ValueError):
        return None
    if not left or not right or any(left[2][k] != right[2][k] for k in left[2].keys() & right[2].keys()):
        return None
    # Only visit equally labelled successors of a reachable pair. Each left edge
    # needs one surviving right successor. A cycle may retain a valid branch.
    root = left[0], right[0]
    todo, obligations = {root}, {}
    while todo:
        pair = x, y = todo.pop()
        observation, edges = left[1][x]
        counterpart, options = right[1][y]
        groups = []
        obligations[pair] = groups
        if observation != counterpart:
            groups.append(set())
            continue
        for label, targets in edges.items():
            for target in targets:
                candidates = {(target, nxt) for nxt in options.get(label, ())}
                groups.append(candidates)
                todo.update(candidates - obligations.keys())
    live = set(obligations)
    while root in live:
        rejected = {pair for pair in live if any(group.isdisjoint(live) for group in obligations[pair])}
        if not rejected:
            return True
        live -= rejected
    return False


def order_truth(a, b, mode="default", *, use="recall", legacy=False):
    """Prove, disprove or leave open a directed comparison of two order materials."""
    left, right = _order_definition(a), _order_definition(b)
    if (a["domain"] != b["domain"] or left is None or key(left) != key(right)
            or ("definition" in a) != ("definition" in b) or use not in left.get("uses", ["recall"])):
        return None
    op = left["comparison"]
    if mode == "subsequence" and op == "prefix":
        op = mode
    elif mode not in ("default", op):
        return None
    if op == "simulates":
        # Only the old public endpoint view used this label for set inclusion.
        if not legacy or left != _builtin_order("mechanism", 1):
            return _simulation_order(a, b)
        op = "transition_subset"
    if op not in ("subset", "extension", "implies", "submap", "transition_subset",
                  "prefix", "subsequence", "refines"):
        return None
    for value in (a, b):
        lower, upper = value["known"], value["possible"]
        verify(isinstance(lower, list) and all(isinstance(x, str) for x in lower)
               and (upper is None or isinstance(upper, list) and all(isinstance(x, str) for x in upper)
                    and _order_within(lower, upper, left["comparison"])),
               "Order witness escaped its possible bound")
    if op == "refines":
        return _partition_order(a, b)
    if b["possible"] is not None and not _order_within(a["known"], b["possible"], op):
        return False
    if op == "prefix":
        n = min(len(a["known"]), len(b["known"]))
        if a["known"][:n] != b["known"][:n]:
            return False
    return True if a["possible"] is not None and _order_within(a["possible"], b["known"], op) else None


def natural_join(factors):
    if factors and factors[0]:
        schema = factors[0][0].keys()
        if all(row.keys() == schema for group in factors for row in group):
            common = set(map(key, factors[0]))
            for group in factors[1:]:
                common.intersection_update(map(key, group))
                if not common:
                    break
            return common
    joined = [dict()]
    for group in factors:
        if not group or not joined:
            return set()
        # Only index keys guaranteed to occur on both sides. Any extra shared
        # variables still constrain the pair, including typed null/false/zero.
        common = sorted(set.intersection(*(set(row) for row in (*joined, *group))))
        indexed = defaultdict(list)
        for value in group:
            indexed[tuple(key(value[k]) for k in common)].append(value)
        merged = {}
        for existing in joined:
            for value in indexed[tuple(key(existing[k]) for k in common)]:
                if all(key(existing[k]) == key(value[k]) for k in existing.keys() & value.keys()):
                    row = existing | value
                    merged[key(row)] = row
        joined = list(merged.values())
    return {key(row) for row in joined}


def _projection_columns(definition):
    program = definition.get("program")
    verify(isinstance(program, dict) and set(program) == {"op", "input", "columns"}
           and program["op"] == "project" and program["input"] == "object"
           and isinstance(program["columns"], list) and program["columns"]
           and all(type(c) is int and 1 <= c <= 5 for c in program["columns"])
           and sorted(set(program["columns"])) == program["columns"],
           "Invalid projection over public object incidence")
    expected = dict(name="projection_" + semantic_digest(program), role="member", unit="incidence",
                    version=1, comparison="subset", program=program, clock="command", frame="subject",
                    phase="before", uses=["recall"])
    verify(definition == expected, "Projection lost its definition, clock, frame, phase or allowed use")
    return [column - 1 for column in program["columns"]]


_MEMBER_ATTRIBUTE = dict(name="attribute", role="member", unit="relative-component-color",
                         version=2, comparison="extension")


def _check_member_extent(values, subject):
    """Reconstruct the least (x,y) of each four-connected same-colour component."""
    attribute = values["attribute"]
    if attribute["definition"] != _MEMBER_ATTRIBUTE:
        verify(not (subject or "").startswith("count-domain-"), "Missing count member attribute")
        return
    if subject is None:
        verify(not attribute["known"] and attribute["possible"] is None, "Unbound members were closed")
        return
    verify(subject.startswith("count-domain-"), "Count member reading without its domain")
    objects = values["object"]
    verify(objects["known"] == objects["possible"], "Partial member support")
    pixels = {}
    for atom in objects["known"]:
        _, _, x, y, color = json.loads(atom)
        verify((x, y) not in pixels, "Duplicate position in member support")
        pixels[x, y] = color
    extent = []
    for origin in sorted(pixels):
        if origin not in pixels:
            continue
        color = pixels.pop(origin)
        extent.append(key([*origin, color]))
        stack = [origin]
        while stack:
            x, y = stack.pop()
            for point in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if pixels.get(point) == color:
                    del pixels[point]
                    stack.append(point)
    verify(attribute["known"] == attribute["possible"] == sorted(extent), "Incorrect member color or location")


def _public_order_atom(atom, axis, action, member=False):
    row = json.loads(atom)
    verify(key(row) == atom, "Noncanonical order atom")
    if axis in ("time", "condition"):
        verify(type(row) is int and 0 <= row <= (7 if axis == "time" else 15),
               "Invalid public command or color")
    elif member:
        verify(isinstance(row, list) and len(row) == 3 and all(type(x) is int for x in row)
               and 0 <= row[2] <= 15, "Invalid member attribute")
    elif axis in ("set", "attribute"):
        verify(isinstance(row, list) and len(row) == 2 and all(type(x) is int for x in row),
               "Invalid public location")
    elif axis == "object":
        verify(isinstance(row, list) and len(row) == 5 and row[:2] == ["selected", "contains"]
               and all(type(x) is int for x in row[2:]) and 0 <= row[4] <= 15, "Invalid object incidence")
    elif axis == "mechanism":
        verify(isinstance(row, list) and len(row) == 3 and all(type(x) is int for x in row)
               and row[0] == action and all(0 <= x <= 15 for x in row[1:]), "Invalid transition endpoint")


def _checked_order_value(value, schema, signed):
    expected = {"axis", "domain", "known", "possible"}
    if signed:
        expected.add("definition")
    verify(isinstance(value, dict) and set(value) == expected, "Mixed or malformed order material")
    d = _order_definition(value)
    axis = value["axis"]
    if axis in _ORDER_VIEWS:
        verify(d == _builtin_order(axis, schema) or schema >= 3 and d == _MEMBER_ATTRIBUTE,
               "Wrong public association definition")
    else:
        verify(schema >= 2 and d is not None, "Unrecognized public association axis")
        _projection_columns(d)
    domain = value["domain"]
    verify(re.fullmatch(r"public-association/v1/[1-7]/" + re.escape(axis), domain),
           "Wrong public association domain")
    action = int(domain.split("/")[2])
    for name in ("known", "possible"):
        bound = value[name]
        if name == "possible" and (bound is None or bound == value["known"]):
            continue
        verify(isinstance(bound, list) and all(isinstance(atom, str) for atom in bound)
               and (axis == "time" or sorted(set(bound)) == bound), "Unordered or repeated association members")
        for atom in bound:
            _public_order_atom(atom, axis, action, d == _MEMBER_ATTRIBUTE)
        if schema >= 5 and axis == "time":
            verify((action != 7 or not bound) and all(atom in ("1", "2", "3", "4", "5", "6") for atom in bound),
                   "Association history crossed an isolated action or reset")
    verify(value["possible"] is None or _order_within(value["known"], value["possible"], d["comparison"]),
           "Association witness escaped its possible bound")
    return axis, domain


def _check_projections(values):
    def project(bound, columns):
        if bound is None:
            return None
        result = set()
        for atom in bound:
            row = json.loads(atom)
            result.add(key([row[c] for c in columns]))
        return sorted(result)

    pixels = sorted({key(json.loads(atom)[2:4]) for atom in values["object"]["known"]})
    verify(pixels == values["set"]["known"], "Object incidence and selected support disagree")
    for axis in values.keys() - _ORDER_VIEWS.keys():
        value = values[axis]
        columns = _projection_columns(value["definition"])
        for bound in ("known", "possible"):
            verify(value[bound] == project(values["object"][bound], columns),
                   "Order projection disagrees with the bound object rows")


def _check_projection_cover(info, by_instance):
    """Recompute all minimal separators from unprojected public incidences."""
    evidence = info["contrasts"]
    ref = evidence["ref"]
    verify(info["eligible"].get(ref) == info["query_event"]
           and all(by_instance[ref][r["axis"]]["value"] == r for r in info["requests"]),
           "Projection used another query binding")

    def closed(instance, axis):
        v = by_instance[instance][axis]["value"]
        return v["known"] if v["known"] == v["possible"] else None

    subject, outcome = closed(ref, "object"), closed(ref, "mechanism")
    eligible, residual = [], []
    for rival in sorted(info["eligible"].keys() - {ref}):
        other, effect = closed(rival, "object"), closed(rival, "mechanism")
        if outcome is None or effect is None:
            reason = "open_outcome"
        elif effect == outcome:
            continue
        elif not subject or not other:
            reason = "unread_subject"
        elif subject == other:
            reason = "same_subject"
        elif set(subject) <= set(other):
            reason = "contained_subject"
        else:
            eligible.append(rival)
            continue
        residual.append(dict(id=rival, reason=reason))

    alternatives = []
    if eligible:
        rows = {i: [json.loads(x) for x in closed(i, "object")] for i in [ref, *eligible]}

        def values(i, columns):
            return {tuple(x[j - 1] for j in columns) for x in rows[i]}

        def survives(columns):
            target = values(ref, columns)
            return next((i for i in eligible if target <= values(i, columns)), None)

        for columns in ([5], [4], [3], [4, 5], [3, 5], [3, 4], [3, 4, 5]):
            if survives(columns) is not None:
                continue
            deletions = [dict(column=j, rival=survives(set(columns) - {j})) for j in columns]
            if all(d["rival"] is not None for d in deletions):
                alternatives.append(dict(columns=columns, deletions=deletions))
    full = info.get("order_schema", 1) >= 8
    active = [a["columns"] for a in alternatives] if full else [a["columns"] for a in alternatives[:1]]
    if full:
        axes = {v["axis"] for v in info["requests"]}
        for name in info["eligible"]:
            factors = by_instance[name]
            verify(factors.keys() == axes and all(factors[axis]["indexed"] == factors["object"]["indexed"]
                   for axis in axes - _ORDER_VIEWS.keys()), "Stale or detached association projection")
    selected = active[0] if len(active) == 1 else []
    expected = dict(ref=ref, eligible=eligible, unresolved=residual, alternatives=alternatives, selected=selected)
    dynamic = [v["definition"]["program"]["columns"] for v in info["requests"] if v["axis"] not in _ORDER_VIEWS]
    verify(key(evidence) == key(expected) and dynamic == active,
           "Projection ignored a rival, lost a residual or changed a deletion witness")


def _checked_order_index(info, sequence, cutoff, schema):
    packet, requests = info["input"], info["requests"]
    checkpoint = packet["contents"]
    verify(packet["stamp"] == semantic_digest(checkpoint), "Order checkpoint lost its canonical material")
    verify(isinstance(requests, list) and requests and info["consumer"] == "recall_associations",
           "Missing association request or consumer")
    signed = schema >= 2 or "definition" in requests[0]
    groups = [_checked_order_value(r, schema, signed) for r in requests]
    axes = [axis for axis, domain in groups]
    verify(axes[:len(_ORDER_VIEWS)] == list(_ORDER_VIEWS) and len(set(axes)) == len(axes),
           "Missing, repeated or reordered public order axis")
    versions = {(axis, domain): version for axis, domain, version in checkpoint["versions"]}
    closed = set(map(tuple, checkpoint["closed"]))
    verify(len(versions) == len(checkpoint["versions"]) and len(closed) == len(checkpoint["closed"])
           and closed <= versions.keys() and all(type(v) is int and v > 0 for v in versions.values()),
           "Repeated or malformed association epoch or closure")
    eligible, event = info["eligible"], info["query_event"]
    verify(cutoff in sequence and public_read_set(eligible.values(), cutoff, sequence)
           and event in eligible.values(), "Association instance has no original observation")
    by_instance, identifiers, by_group = defaultdict(dict), set(), defaultdict(list)
    # Only reconstruct buckets addressed by this query. A bucket retains the
    # full member, so a digest collision cannot prove semantic equality.
    postings = {(r["axis"], r["domain"], sha256(atom.encode()).hexdigest()): defaultdict(list)
                for r in requests for atom in r["known"]}
    for row in checkpoint["rows"]:
        value, binding, reads, identity = row["value"], row["bindings"], row["reads"], row["id"]
        axis, domain = group = _checked_order_value(value, schema, signed)
        instance, source = binding["instance"], binding["event"]
        verify(group in versions and type(row["indexed"]) is bool and identity not in identifiers
               and identity == instance + "/" + axis
               and re.fullmatch(re.escape(source) + r"/[0-9a-f]{64}(?:/.+)?", instance)
               and set(binding) == {"event", "instance", "subject"}
               and (binding["subject"] is None or isinstance(binding["subject"], str)),
               "Invalid association scope or record identity")
        prior = set(reads) - {source, instance}
        verify(source in sequence and sequence[source] <= sequence[cutoff]
               and reads == sorted(prior | {source, instance}) and len(prior) == 1
               and public_read_set(prior, source, sequence)
               and sequence[next(iter(prior))] < sequence[source], "Invalid association provenance")
        if by_instance[instance]:
            first = next(iter(by_instance[instance].values()))
            verify(first["bindings"] == binding and first["reads"] == reads
                   and first["value"]["domain"].rsplit("/", 1)[0] == domain.rsplit("/", 1)[0],
                   "Order factors describe different occurrences")
        identifiers.add(identity)
        by_instance[instance][axis] = row
        by_group[group].append(row)
        if row["indexed"]:
            for atom in set(value["known"]):
                bucket = postings.get((axis, domain, sha256(atom.encode()).hexdigest()))
                if bucket is not None:
                    bucket[identity].append(atom)
    for rows in by_instance.values():
        verify(_ORDER_VIEWS.keys() <= rows.keys(), "An association instance lost a primitive dimension")
        values = {axis: row["value"] for axis, row in rows.items()}
        _check_projections(values)
        if schema >= 3:
            _check_member_extent(values, rows["attribute"]["bindings"]["subject"])
    for instance, source in eligible.items():
        rows = by_instance.get(instance, {})
        verify(all(axis in rows and rows[axis]["bindings"]["event"] == source
                   and rows[axis]["value"]["domain"] == domain for axis, domain in groups),
               "Eligible association changed instance, domain or selected dimensions")
    verify(any(source == event and all(by_instance[instance][r["axis"]]["value"] == r for r in requests)
               for instance, source in eligible.items()), "Order requests do not identify a single query instance")
    verify(("contrasts" in info) == (schema >= 4), "Mismatched projection receipt version")
    if schema >= 4:
        _check_projection_cover(info, by_instance)
    return checkpoint, groups, closed, by_group, postings


def _order_posting_hits(info, postings):
    # Rebuild the posting proof independently. Temporal repetitions are distinct
    # requests for the same bucket, each record occurs once per bucket.
    hits, collisions = 0, []
    reported = iter(info["postings"])
    for request in info["requests"]:
        axis, domain = request["axis"], request["domain"]
        for atom in request["known"]:
            digest = sha256(atom.encode()).hexdigest()
            bucket = postings[axis, domain, digest]
            if not bucket:
                continue
            expected = dict(axis=axis, domain=domain, atom=atom, digest=digest, records=sorted(bucket))
            verify(next(reported, None) == expected, "Association posting changed its atom, digest or scope")
            hits += len(bucket)
            for members in bucket.values():
                if any(member != atom for member in members):
                    collisions.append(dict(atom=atom, others=sorted(members), sha256=digest))
    sentinel = object()
    verify(next(reported, sentinel) is sentinel, "Unexpected additional association posting")
    return hits, collisions


def order_read(info, state, ref, sequence, cutoff, *, frontier=None):
    """Verify a complete public recall before crediting any evidence."""
    try:
        return _replay_order(info, state, ref, sequence, cutoff, frontier)
    except (AttributeError, KeyError, IndexError, TypeError) as exc:
        raise ValueError("Malformed association checkpoint or request") from exc


def _replay_order(info, state, ref, sequence, cutoff, frontier):
    schema = info.get("order_schema", 1)
    verify(type(schema) is int and schema in (1, 2, 3, 4, 5, 6, 7, 8), "Unknown order receipt schema")
    verify(("context" in info) == (schema >= 6) and ("spatial" in info) == (schema >= 7)
           and ("projection_votes" in info) == (schema >= 8) and ("shape_hints" in info) == (schema >= 8)
           and ("guard_use" in info) == (schema >= 8),
           "Missing contextual reader contract")
    verify(info.get("role_semantics") == ("present-or-unbound" if schema >= 3 else None),
           "Missing or incompatible role semantics")
    checkpoint, groups, closed, by_group, postings = _checked_order_index(
        info, sequence, cutoff, schema)
    hits, collisions = (0, [])
    if schema >= 2 or "postings" in info:
        hits, collisions = _order_posting_hits(info, postings)
    known, possible, reads = [], [], set()
    for request, group in zip(info["requests"], groups):
        yes, maybe = [], []
        for row in by_group[group]:
            truth = order_truth(request, row["value"], legacy=schema == 1)
            if truth is not False:
                reads.update(row["reads"])
                maybe.append(row["bindings"])
                # Public receipt rows share an immutable event/instance key.
                # The index check above requires identical bindings on every
                # axis, so their possible join needs no wildcard expansion.
                if truth is True and (schema < 3 or row["bindings"]["subject"] is not None):
                    yes.append(row["bindings"])
        known.append(yes)
        possible.append(maybe)
    yes, maybe = natural_join(known), natural_join(possible)
    unknown = maybe - yes
    verify(sorted(yes) == sorted(map(key, info["known"])) and sorted(unknown) == sorted(map(key, info["unknown"]))
           and sorted(reads) == info["reads"], "Association recall lost an unknown, shared binding or source")
    missing = [[axis, domain] for axis, domain in groups if (axis, domain) not in closed]
    verify(info["missing"] == missing, "Indexed range falsely claims completeness")
    if schema >= 2 or "shared_conflict" in info:
        conflict = None
        if not maybe and not missing:
            failed = next(i for i in range(1, len(groups) + 1) if not natural_join(possible[:i]))
            prefix = [dict(axis=axis, domain=domain, candidates=len(rows))
                      for (axis, domain), rows in zip(groups[:failed], possible[:failed])]
            variables = sorted({k for factor in possible[:failed] for row in factor for k in row})
            conflict = dict(failed=failed, axes=prefix, variables=variables,
                            reason="empty_dimension" if not possible[failed - 1] else "no_shared_assignment")
        verify(key(info["shared_conflict"]) == key(conflict), "Incorrect shared binding conflict")
    exact = {json.loads(row)["instance"] for row in yes}
    functional = {json.loads(row)["instance"] for row in natural_join([
        rows for (axis, _), rows in zip(groups, known) if axis in ("mechanism", "condition")])}
    ranked = info["ranked"]
    contexts = {}
    if schema >= 6:
        from tests.bench.v21_order_context import replay_context

        instances = defaultdict(dict)
        for r in checkpoint["rows"]:
            instances[r["bindings"]["instance"]][r["value"]["axis"]] = r
        contexts = replay_context(info, instances)
    if schema >= 8:
        from scripts.v22_order_frontier import check_ranking

        check_ranking(info, known, possible, exact, functional, contexts, len(_ORDER_VIEWS), frontier)
        if frontier is not None:
            frontier.update(event=info["query_event"], cutoff=cutoff)
    else:
        projected = {row["instance"] for (axis, _), rows in zip(groups, known) if axis not in _ORDER_VIEWS
                     for row in rows}
        priorities = [(v not in exact, v not in functional, v not in projected, contexts.get(v, 1)) for v in ranked]
        verify(sorted(ranked) == sorted(info["eligible"]) and priorities == sorted(priorities),
               "Production association recall discarded or misranked a matching instance")
    for axis in _ORDER_VIEWS:
        state.record("P13", axis, ref)
    if yes:
        for tag in ("provenance", "consumer"):
            state.record("P13", tag, ref)
        state.record("P14", "joint_enumeration", ref)
        state.record("P14", "shared_binding", ref)
    if missing or unknown:
        state.record("P13", "unknowns", ref)
        state.record("P14", "unknowns", ref)
    for _ in range(hits):
        state.record("P15", "canonical_hit", ref)
    for collision in collisions:
        state.record("P15", "content_collision", dict(ref, **collision))
    return info["query_event"], checkpoint, ranked


def compute_wire(value):
    if value is None:
        return b"n"
    if isinstance(value,bool):
        return b"t" if value else b"f"
    if isinstance(value,int):
        return f"i{value};".encode()
    if isinstance(value,float):
        return b"d"+struct.pack(">d",value).hex().encode()+b";"
    if isinstance(value,str):
        raw=value.encode()
        return b"s"+str(len(raw)).encode()+b":"+raw
    if isinstance(value,list):
        return b"["+b"".join(map(compute_wire,value))+b"]"
    return b"{"+b"".join(compute_wire(k)+compute_wire(value[k]) for k in sorted(value))+b"}"


def wire_hash(value):
    return sha256(compute_wire(value)).hexdigest()


def protocol_values(value, observed, state, ref):
    if value is None:
        observed.add("null")
    elif value is False:
        observed.add("false")
    elif isinstance(value,(int,float)) and not isinstance(value,bool) and value==0:
        observed.add("zero")
    elif isinstance(value,str) and not value.isascii():
        observed.add("unicode")
    elif isinstance(value,list):
        for x in value:
            protocol_values(x,observed,state,ref)
    elif isinstance(value,dict):
        for k,x in value.items():
            protocol_values(k,observed,state,ref)
            protocol_values(x,observed,state,ref)


def exact_number(value):
    if isinstance(value,list):
        return Fraction(int(value[0]),int(value[1]))
    return Fraction(str(value))


def bool_formula(node,bits):
    op = node["op"]
    if op=="constant":
        return node["value"]
    if op=="cube":
        return all(bits[i] is b for i,b in node["literals"])
    if op=="not":
        return not bool_formula(node["arg"],bits)
    if op in ("or","and"):
        return (any if op=="or" else all)(bool_formula(arg,bits) for arg in node["args"])
    raise ValueError("Unknown Boolean factor operation "+op)


def explicit_literal_rows(order, formula):
    """Read a disjunction of complete points without expanding the whole truth table."""
    cubes = formula["args"] if formula["op"] == "or" else [formula]
    active, rows = set(order), set()
    for cube in cubes:
        if cube["op"] == "constant" and cube["value"] is False:
            continue
        if cube["op"] != "cube":
            return None
        labels = cube["literals"]
        verify(all(type(i) is int and i in active and type(v) is bool for i, v in labels),
               "Literal cube changed its active variables")
        assignment = dict(labels)
        if any(assignment[i] != v for i, v in labels):
            continue
        if assignment.keys() != active:
            return None
        rows.add(tuple(assignment[i] for i in order))
    return rows


def small_boolean_rows(order, formula):
    """Bound a conjunction by one required set of complete points, then test the original formula."""
    active = set(order)

    def well_scoped(node):
        # Do not let a sparse condition hide a malformed branch the original
        # evaluation would visit on an assignment outside that condition.
        op = node["op"]
        if op == "constant":
            return type(node["value"]) is bool
        if op == "cube":
            return all(type(i) is int and i in active and type(v) is bool for i, v in node["literals"])
        if op == "not":
            return well_scoped(node["arg"])
        return op in ("and", "or") and all(well_scoped(child) for child in node["args"])

    points = None
    if len(active) == len(order) and well_scoped(formula):
        clauses = formula["args"] if formula["op"] == "and" else (formula,)
        for clause in clauses:
            rows = explicit_literal_rows(order, clause)
            if rows is not None and (points is None or len(rows) < len(points)):
                points = rows
                if not points:
                    break
    if points is None:
        points = product((False, True), repeat=len(order))
    return {row for row in points if bool_formula(formula, dict(zip(order, row)))}


def exact_literal_counts(order, rows, target, bits, semiring, weights):
    """Sum each satisfying assignment once, including all active variable weights."""
    def wire(x):
        return [str(x.numerator), str(x.denominator)]

    def coefficient(pair):
        n, d = pair
        verify(isinstance(n, str) and isinstance(d, str) and int(d) > 0, "Invalid rational literal weight")
        value = Fraction(int(n), int(d))
        verify(wire(value) == pair, "Noncanonical rational literal weight")
        return value

    def measure(total, joint):
        return dict(total=wire(total), joint=wire(joint),
                    conditional=wire(Fraction(joint, total)) if total else None)

    active = set(order)
    verify(len(active) == len(order) and all(type(bit) is int and bit >= 0 for bit in order)
           and len(set(bits)) == len(bits)
           and all(type(bit) is int and bit in active for bit in bits), "Invalid requested literal domain")
    labels = {}
    for bit, pair in weights:
        verify(type(bit) is int and bit not in labels and len(pair) == 2, "Repeated or incomplete literal weights")
        labels[bit] = tuple(map(coefficient, pair))
    verify((semiring == "natural_count" and not labels) or
           (semiring == "rational_sum_product" and labels.keys() == active),
           "Literal weights do not match the semiring and active variables")
    total = joint = 0
    indices = {bit: i for i, bit in enumerate(order)}
    columns = {bit: indices[bit] for bit in bits}
    cells = {bit: [[0, 0], [0, 0]] for bit in bits}
    for row in rows:
        mass = 1
        if labels:
            for bit, selected in zip(order, row, strict=True):
                mass *= labels[bit][selected]
        hit = mass if row in target else 0
        total += mass
        joint += hit
        for bit, column in columns.items():
            cell = cells[bit][row[column]]
            cell[0] += mass
            cell[1] += hit
    return dict(semiring=semiring, unconditional=measure(total, joint),
                literals=[dict(bit=bit, negative=measure(*cells[bit][0]), positive=measure(*cells[bit][1]))
                          for bit in bits])


def compute_transactions(rows,state,sequence):
    handles, released, seen_leases, sessions = {}, set(), defaultdict(set), defaultdict(set)
    facts = defaultdict(set)
    large_handles, large_formulas = {}, {}
    for ref,outer in sorted(rows,key=lambda x:(sequence[x[1]["cutoff"]],x[1]["body"]["response"]["requested_scope"].get("request_id") or -1)):
        body = outer["body"]
        op, inp, response = body["operation"],body["input"],body["response"]
        requested, status, value = response["requested_scope"],response["execution_status"],response["value"]
        verify(requested["protocol"]=="compute/v2" and requested["operation"]==op,"Mixed compute protocol")
        if "input_digest" in requested:
            verify(requested["backend_pin"]==body["backend"] and wire_hash(inp)==requested["input_digest"],
                   "Compute receipt altered its backend or input")
            state.record("I01","canonical",ref)
        values = set()
        protocol_values([inp,response],values,state,ref)
        for name in values:
            state.record("I01",name,ref)
        if status!="completed":
            verify(value is None and response["semantic_status"]=="unknown" and response["completeness"]!="complete",
                   "Unfinished computation claimed a value")
            if status in ("unsupported","invalid_input","failed","incomplete"):
                state.record("I04",status,ref)
            state.record("I04","unknown",ref)
            if status=="invalidated" and "session" in key(inp):
                state.record("I07","stale_rejected",ref)
            if status=="invalid_input" and op in ("contract_rational","apply_bool","entails_bool") and (
                    any(s in str(response["detail"]).lower() for s in ("algebra","boolean","coefficient"))):
                state.record("P11","invalid_algebra_rejected",ref)
            continue
        verify(response["read_dependencies"]==[{"field":k,"sha256":wire_hash(v)} for k,v in sorted(inp.items())],
               "Compute result lost a frozen input dependency")
        if response["completeness"]=="complete":
            verify(response["covered_scope"]==requested and not response["remaining_work"],
                   "A complete worker result kept an unresolved scope")
        state.record("I04","completed",ref)
        state.record("I01","worker_roundtrip",ref)
        if value==[]:
            state.record("I04","value_empty",ref)
        if value==0 and not isinstance(value,bool) or value=="0":
            state.record("I04","value_zero",ref)
        if response["semantic_status"]=="unknown":
            state.record("I04","unknown",ref)
        if isinstance(value,dict) and "session" in value:
            sessions[body["backend"]].add(value["session"])
        if op=="capabilities" and value.get("backend")=="atddc":
            facts["caps"].add(body["backend"])
        if op=="compile_bool":
            removed = {edit["bit"] for edit in inp["layout"].get("edits", ()) if edit["kind"] == "remove"}
            order = [i for i in inp["layout"]["order"] if i not in removed]
            peak,elapsed=body.get("worker_peak_bytes"),body.get("elapsed_ns")
            if type(peak) is int and peak>0 and type(elapsed) is int and elapsed>0 and len(order)>16:
                dense_min=(2**len(order)+7)//8
                measured=dict(ref,variables=len(order),dense_min_bytes=dense_min,peak_bytes=peak,elapsed_ns=elapsed)
                large_handles[key(value)]=measured
                state.record("P17","large_relation",measured)
                if len(compute_wire(inp))<dense_min:
                    state.record("P17","compressed_input",measured)
                if peak<dense_min:
                    state.record("P17","no_dense_expansion",measured)
                state.record("P17","peak_bytes",measured); state.record("P17","cost",measured)
            if len(order)<=16:
                table = small_boolean_rows(order, inp["formula"])
                handles[key(value)]=(order,table)
            else:
                large_formulas[key(value)] = order, inp["formula"]
        elif op in ("condition_bool","project_bool","rotate_bool","apply_bool") and any(
                key(inp.get(k)) in large_handles for k in ("value","left","right")):
            source=next(large_handles[key(inp[k])] for k in ("value","left","right") if key(inp.get(k)) in large_handles)
            large_handles[key(value)]=source
            state.record("P17","actual_update",dict(ref,source=source["operation_sha256"]))
        elif op=="condition_bool" and key(inp["value"]) in handles:
            order, rows = handles[key(inp["value"])]
            mask = {inp["bit"]:inp["selected"]}
            left = [i for i in order if i not in mask]
            remaining = {tuple(r[order.index(i)] for i in left) for r in rows
                         if all(r[order.index(i)]==b for i,b in mask.items())}
            handles[key(value)] = (left,remaining)
            facts["condition"].add(key(value))
        elif op=="project_bool" and key(inp["value"]) in handles:
            order, rows = handles[key(inp["value"])]
            removed = set(inp["bits"])
            left = [i for i in order if i not in removed]
            if removed:
                reduced = {tuple(r[order.index(i)] for i in left) for r in rows}
                handles[key(value)] = (left,reduced)
                facts["eliminate"].add(key(value))
                if len(reduced)<len(rows):
                    facts["exists"].add(key(value))
        elif op=="apply_bool" and key(inp["left"]) in handles and key(inp["right"]) in handles:
            order,a=handles[key(inp["left"])]
            order_b,b=handles[key(inp["right"])]
            if order==order_b:
                combine={"or":set.union,"and":set.intersection,"xor":set.symmetric_difference}
                if inp["op"] in combine:
                    handles[key(value)] = (order,combine[inp["op"]](a,b))
                    if inp["op"]=="or":
                        facts["boolean_or"].add(key(value))
        elif op == "count_literals":
            model, goal = key(inp["value"]), key(inp["target"])
            verify(response["result_kind"] == "Relation" and response["completeness"] == "complete"
                   and response["semantic_status"] == "available" and model not in released and goal not in released
                   and inp["value"]["session"] == inp["target"]["session"], "Literal batch used an invalid lease or result")
            if model in handles and goal in handles:
                order, points = handles[model]
                other, target = handles[goal]
            elif model in large_formulas and goal in large_formulas:
                order, formula = large_formulas[model]
                other, target_formula = large_formulas[goal]
                verify(order == other, "Sparse literal batch changed the target variable order")
                points = explicit_literal_rows(order, formula)
                if points is None:
                    state.literal_batches["unexpanded_domain"] += 1
                    continue
                target = {row for row in points if bool_formula(target_formula, dict(zip(order, row)))}
            else:
                state.literal_batches["missing_operands"] += 1
                continue
            verify(order == other, "Literal batch changed the model or target variable order")
            expected = exact_literal_counts(order, points, target, inp["bits"], inp["semiring"], inp["weights"])
            verify(compute_wire(value) == compute_wire(expected),
                   "Literal batch differs from independent finite conditional counts")
            # This certifies the requested masses. Constant graphs can bypass
            # tensor contraction even on a multi-bit request.
            size = ("total", "single", "multi")[min(2, len(inp["bits"]))]
            state.literal_batches[f'verified_{inp["semiring"]}_{size}'] += 1
        elif op=="count_models" and key(inp["value"]) in handles:
            handle=key(inp["value"])
            order,rows = handles[handle]
            verify(response["result_kind"]=="Integer" and int(value)==len(rows),"Boolean model count differs from enumeration")
            state.record("P11","count",ref)
            state.record("I06","count",ref)
            state.record("P16","boolean_atdd",ref)
            if not order or len(order)==1:
                state.record("I06","one_variable" if order else "zero_variable",ref)
            if handle in facts["exists"]:
                state.record("P16","exists_not_sum",ref)
                state.record("P11","boolean_exists",ref)
            for operation in ("boolean_or","eliminate","condition","rotation"):
                if handle in facts[operation]:
                    state.record("I06",operation,ref)
        elif op=="entails_bool" and key(inp["left"]) in handles and key(inp["right"]) in handles:
            o,a=handles[key(inp["left"])]; p,b=handles[key(inp["right"])]
            if o==p:
                difference=a-b
                verify(value["entailed"]==bool(not difference),"Boolean implication differs from direct enumeration")
                state.record("I05","boolean",ref)
                state.record("I05","nonempty" if a else "empty",ref)
                if difference:
                    model=dict(value["counterexample"])
                    verify(tuple(model[i] for i in o) in difference,"Boolean counterexample is outside the difference")
                    state.record("I05","counterexample",ref)
        elif op=="rotate_bool" and key(inp["value"]) in handles:
            handles[key(value)]=handles[key(inp["value"])]
            facts["rotation"].add(key(value))
        elif op in ("evaluate_bool","evaluate_bool_batch") and key(inp["value"]) in handles:
            handle=key(inp["value"]); order,truth=handles[handle]
            checks=inp["assignments"] if op=="evaluate_bool_batch" else [inp["assignment"]]
            expected=[tuple(dict(row)[i] for i in order) in truth for row in checks]
            verify((value if op=="evaluate_bool_batch" else [value])==expected,"ATDD point evaluation changed a Boolean result")
            state.record("P16","boolean_atdd",ref)
            if handle in facts["rotation"]:
                state.record("I06","rotation",ref)
        elif op=="synthesize_guard" and "witness" in value:
            from tests.bench.v14_policy_evidence import checked_view_conflict
            verify(value["status"]=="no_solution" and value["reason"]=="ambiguous_observed_features",
                   "A synthesis conflict has a contradictory disposition")
            checked_view_conflict([row["features"] for row in inp["samples"]],
                                  [row["expected"] for row in inp["samples"]],
                                  dict(value["witness"],status="insufficient"))
        elif op=="synthesize_guard" and value.get("status")=="solution":
            from tests.bench.v14_policy_evidence import logic
            samples=inp["samples"]
            verify(samples and all(logic(value["guard"],dict(zip(inp["features"],row["features"],strict=True))) is row["expected"]
                                   for row in samples),"Actual SyGuS AST fails its finite input examples")
            state.record("I11","synthesized_ast",ref)
            state.record("I11","training_replay",ref)
        elif op=="contract_rational":
            order=inp["layout"]["order"]; network=inp["network"]; fixed=dict(inp["assignment"])
            if len(order)>16 or network["kind"] not in ("terms","scalar"):
                continue
            terms=network.get("terms",[])
            total=Fraction(0)
            for assignment in product((False,True),repeat=len(order)):
                bits=dict(zip(order,assignment))
                if all(bits[i]==b for i,b in fixed.items()):
                    total+=exact_number(network["value"]) if network["kind"]=="scalar" else sum(
                        (exact_number(t["weight"]) for t in terms if all(bits[i]==b for i,b in t["literals"])),Fraction(0))
            verify(total==Fraction(int(value["numerator"]),int(value["denominator"])) and response["result_kind"]=="Rational",
                   "Signed rational marginal differs from direct finite sum")
            state.record("P11","rational",ref); state.record("P16","rational_ttn",ref)
            state.record("I05","exact_rational",ref)
            if fixed and set(order)-set(fixed):
                state.record("P16","variable_split",ref)
            if any(exact_number(t["weight"])<0 for t in terms):
                state.record("P11","signed",ref); state.record("P16","signed",ref)
        elif op=="acquire":
            old=inp["value"]
            verify(value["lease_id"]==inp["lease_id"] and all(old[k]==value[k] for k in old if k!="lease_id"),
                   "Acquisition changed the object or bound the wrong lease")
            if key(old) in handles:
                handles[key(value)]=handles[key(old)]
            if key(old) in large_formulas:
                large_formulas[key(value)]=large_formulas[key(old)]
            target=(value["session"],value["object"])
            seen_leases[target].update([old["lease_id"],value["lease_id"]])
            state.record("I07","leases",ref)
        elif op=="release":
            handle=key(inp["value"])
            if handle in released:
                state.record("I07","duplicate_release",ref)
            released.add(handle)
        if "value" in inp and isinstance(inp["value"],dict) and "lease_id" in inp["value"] and op not in ("acquire","release"):
            h=inp["value"]
            if len(seen_leases[(h["session"],h["object"])])>1 and any(
                key(dict(h,lease_id=other)) in released for other in seen_leases[(h["session"],h["object"])] if other!=h["lease_id"]):
                state.record("I07","independent_leases",ref)
    for backend,live in sessions.items():
        if len(live)>1:
            state.record("I07","generation_restart",{"backend":backend,"sessions":sorted(live)})
    return facts


def transition(info,state,ref):
    states,goal=set(map(key,info["states"])),set(map(key,info["goal"]))
    active=info["domain"]=="proven"
    closed=bool(active and info["complete"] and not info["failed"] and states)
    verify(info["possible"]==bool(active and states&goal) and info["guaranteed"]==bool(closed and states<=goal),
           "Incomplete, failed or empty successor set promoted to a guarantee")
    state.record("P12","per_input",ref); state.record("P12","possible",ref)
    if info["guaranteed"]:
        state.record("P12","guaranteed",ref)
    if not closed:
        state.record("I14","open_edge",ref)
        if not states:
            state.record("P12","nonvacuous",ref)
        if not info["complete"]:
            state.record("P12","empirical_open",ref)
    mass=info["mass"]
    weights=info["weights"]
    if mass is None:
        return
    verify(closed and weights is not None,"Open successor distribution produced a probability")
    dist={key(k):exact_number(p) for k,p in weights}
    total=sum(dist.values())
    numerical=any(isinstance(p,float) for _,p in weights)
    verify(set(dist)==states and abs(total-1)<=(Fraction(1,10**6) if numerical else 0)
           and all(0<=p<=1 for p in dist.values()),"Invalid categorical domain")
    correct=sum((p for k,p in dist.items() if k in goal),Fraction(0))/total
    verify(abs(correct-exact_number(mass))<=Fraction(1,10**12),"Wrong goal probability for successor contract")
    state.record("P12","probability",ref); state.record("P11","marginal",ref)


def guard_search_accounting(public, totals, info, readable):
    from tests.bench.v14_numeric_process import checked_guard_costs, digest

    result = checked_guard_costs(info)
    ref = info["certificate"]
    if ref is not None:
        verify(isinstance(ref,str) and re.fullmatch(r"[a-f0-9]{64}",ref), "Guard fit lost its certificate identity")
        path = Path("publication/constructed")/(ref+".json")
        if (public/path).is_file():
            packet = json.loads(read_public_file(public,path)[0])
            cert = packet["certificate"]
            verify(packet["certificate_sha256"] == digest(cert) == ref and cert["guard_generation"] == info["generation"]
                   and [{k:r[k] for k in ("event_ref","before_ref","verdict")} for r in cert["comparison"]]
                   == info["comparisons"], "Guard timing belongs to another published fit")
            totals["matched_certificates"] += 1
    totals["fits"] += 1
    totals["readable_fits" if readable else "pending_sources"] += 1
    totals.update({k:result[k] for k in ("elapsed_ns","maintenance_ns","evaluations","evaluation_ns")})
    totals.update({k+"_ns":v for k,v in result["phases"].items()})
    interrupted = any(p["outcome"] == "evaluation_error" for p in info["generation"]["proposals"])
    if interrupted:
        totals["interrupted"] += 1
    for prefix, hit in [("", result["first"]), *(("joint_" if b["joint"] else "single_", b["first"])
                                                for b in result["blocks"])]:
        totals[prefix+("hits" if hit else "no_hit")] += 1
        if hit:
            totals.update({prefix+"first_"+k:hit[k] for k in ("evaluations","elapsed_ns","maintenance_ns")})


def operation_evidence(public,state,sequence,*,original_sources=None,costs_only=False):
    from tests.bench.v18_query_costs import checked_query_costs, decoder_choice

    rows, order_versions = [],defaultdict(list)
    dependency = count_dependency_version(public)
    state.decoder_choices = {} if dependency == 2 else None
    # Mandatory count dependencies can outnumber diagnostic samples. Keep a
    # compact index and reload only the two sides of an actual transition.
    count_snapshots, count_changes = {}, []
    count_outputs, output_changes, operation_refs = set(), [], set()
    join_changes = []
    costs = defaultdict(dict)

    def original(ref, *, kinds=None):
        raw, _ = read_public_file(public, Path("learning/operations")/(ref+".json"))
        verify(sha256(raw).hexdigest() == ref, "Count dependency changed during verification")
        packet = json.loads(raw)
        if kinds:
            verify(packet["family"] == "relations" and packet["operation"] in kinds and ref in operation_refs,
                   "A physical charge targeted another kind of relation")
        return packet["body"], packet["cutoff"]

    def output_at(ref):
        body, cutoff = original(ref)
        return dict(checked_count_output(body), capture_cutoff=cutoff,
                    readable=public_read_set(body["sources"], cutoff, sequence))
    for path in sorted((public/"learning"/"operations").glob("*.json")):
        raw=path.read_bytes(); item=json.loads(raw)
        if item.get("status") in ("omitted_size","sample_limit"):
            state.omitted[item["operation"]+"/"+item["status"]]+=1
            continue
        if costs_only and item.get("family") not in ("relations", "compute", "query_cost", "guard_generation"):
            continue
        verify(sha256(raw).hexdigest()==path.stem,"Operation receipt content digest differs")
        operation_refs.add(path.stem)
        cutoff,info=item["cutoff"],item["body"]
        verify(cutoff in sequence,"Production operation refers to a missing public prefix")
        identity={"cutoff":cutoff,"operation_sha256":path.stem}
        family,op=item["family"],item["operation"]
        if family=="query_cost":
            ordinal = info["ordinal"]
            generation = costs[info["generation"]]
            verify(type(ordinal) is int and ordinal > 0 and ordinal not in generation,
                   "Query cost ledger duplicated a request")
            generation[ordinal] = path.stem, op
        elif family=="compute":
            rows.append((identity,item))
        elif family in ("policy_sources","policy_determinacy"):
            from tests.bench.v14_construction_process import checked_policy_determinacy
            from scripts.v21_policy_sources import check_policy_source_result
            source=public if original_sources is None else original_sources[cutoff]
            session=source/"learning/session.json"
            if family=="policy_sources":
                check_policy_source_result(source,sequence,cutoff,info,rejected=op)
            else:
                if session.is_file() and read(session).get("policy_evidence_version")==1:
                    verify(info["determinacy"]["version"]==4,"A rejected strategy omitted its confirmation partition")
                checked_policy_determinacy(source,sequence,cutoff,info,rejected=op)
        elif family=="guard_generation" and (op=="search_cost" or "cost" in info):
            verify(op==("unpublished" if info["certificate"] is None else "search_cost"),
                   "Guard cost changed its completion state")
            readable=public_read_set([r[k] for r in info["comparisons"] for k in ("before_ref","event_ref")],cutoff,sequence)
            source=public if original_sources is None else original_sources[cutoff]
            guard_search_accounting(source,state.guard_costs,info,readable)
        elif family=="guard_generation" and op=="unpublished" and not costs_only:
            from tests.bench.v14_numeric_process import checked_guard_generation
            comparisons=info["comparisons"]
            outcomes=checked_guard_generation(info["generation"],comparisons)
            if public_read_set([r[k] for r in comparisons for k in ("before_ref","event_ref")],cutoff,sequence):
                verify(not outcomes["supported"] or outcomes["evaluation_error"],
                       "Unpublished guard search discarded a supported candidate")
        elif family=="relations":
            readable=public_read_set(info["sources"],cutoff,sequence)
            if "maintenance" in info.get("join",{}):
                verify(op == "Join", "Join maintenance was attached to another operation")
                join_changes.append(path.stem)
            if "count_delta" in info:
                verify(op=="Project" and readable, "Projected count was not an ordinary readable projection")
                checked_count_projection(info,cutoff,original,sequence)
                state.count_updates["verified_projection"]+=1
            if op=="JoinFragment":
                verify(readable, "Three-input join used unread public sources")
                checked_three_join(info, cutoff)
                # Execution alone cannot identify which guard read the delivered result.
                state.record("P10","join",identity)
                continue
            if op in ("CountDistinct","CountDistinctUnresolved") and "count_query" in info:
                checked_count_request(info)
            if op in ("CountDistinct","CountDistinctUnresolved") and "count_method" in info and "count_update" not in info:
                checked_count_unresolved(info)
                state.count_updates["unresolved"]+=1
            elif op=="CountDistinct" and "completion_ref" in info["output"]:
                update=info["count_update"]
                checked_count_snapshot(info, required_version=dependency)
                if update["evidence_version"] == 4:
                    output = checked_count_output(info)
                    count_outputs.add(path.stem)
                    if readable and output["transition"] is not None:
                        output_changes.append(path.stem)
                if readable:
                    if state.decoder_choices is not None:
                        choice = decoder_choice(update["derivation"])
                        if choice and choice["selected_smaller"]:
                            method = info["count_method"]["program"]["ref"]
                            state.decoder_choices[cutoff, path.stem, method] = dict(choice=choice, sources=set())
                    count_snapshots.setdefault(update["snapshot"], path.stem)
                    if update["change"] is None:
                        state.count_updates[checked_count_changes(update,info["backend"],{})]+=1
                    else:
                        count_changes.append(path.stem)
                else:
                    state.count_updates["pending_public_sources"]+=1
            if readable:
                finite_relation(info,op,state,identity)
        elif family=="publications":
            from tests.bench.v14_evidence_process import checked_publication
            checked=checked_publication(info,op,public)
            for key_,dimension in (("changed_dependency","relevant_change"),("unrelated_preserved","unrelated_preserved"),
                    ("consumer_rechecked","late_requalified"),("atomic_versions","atomic_versions")):
                if key_ in checked:
                    state.record("I15",dimension,identity)
            for path in (public/"learning").glob("job-*/input/manifest.json"):
                manifest=read(path)
                if manifest!=info["acquired"] or wire_hash([manifest,info["round"]])!=info["job"]:
                    continue
                inputs=[v for k,v in manifest.items() if k.endswith("_file")]
                if not inputs or not all((path.parent/v["path"]).is_file() and sha256(
                        (path.parent/v["path"]).read_bytes()).hexdigest()==v["sha256"] for v in inputs):
                    continue
                if any(read(round_path)==info["round"] for round_path in (path.parent.parent/"output").glob("round-*/result.json")):
                    state.record("I15","original_preserved",identity)
                    break
        elif family=="frontier" and op=="reachability":
            start,goal=key(info["start"]),key(info["goal"])
            graph=defaultdict(set); edge_by_event=defaultdict(set)
            for edge in info["edges"]:
                if not public_read_set(edge["sources"],cutoff,sequence):
                    break
                source,target=key(edge["from"]),key(edge["to"])
                graph[source].add(target)
                for witness in edge["sources"]:
                    edge_by_event[witness].add((source,target))
            else:
                reachable={start}
                while True:
                    next_states={v for u in reachable for v in graph[u]}-reachable
                    if not next_states:
                        break
                    reachable.update(next_states)
                route=info["route"]; live={start}
                for event in route:
                    live={target for source,target in edge_by_event[event] if source in live}
                verify(goal in reachable and goal in live and route,"Published frontier route is not in the observed transitive closure")
                state.record("P10","recursive_closure",identity)
                if len(route)>1:
                    state.record("P12","cross_time",identity)
        elif family=="planning" and op=="empty_abstraction":
            verify(not info["states"] and info["truth"]=="unknown_truth" and info["consumer"]=="verify_control_map",
                   "An empty abstraction acquired a truth or control qualification")
            if info["query_count"]>0:
                state.record("P33","empty_scope",identity)
        elif family=="planning" and op=="state_content" and public_read_set([info["training"]],cutoff,sequence):
            q=info["query"]; contents=bytes.fromhex(q["pixels"])
            verify(sha256(contents).hexdigest()==info["digest"],"State lookup used a foreign content digest")
            matches=[i for i,row in enumerate(info["candidates"],1) if row==q]
            verify(info["position"]==(matches[0] if matches else None),"State lookup skipped complete canonical state comparison")
            state.record("I14","full_content_equal",identity)
            if any(row!=q and sha256(bytes.fromhex(row["pixels"])).hexdigest()==info["digest"] for row in info["candidates"]):
                state.record("I14","natural_collision",identity)
        elif family=="composition" and op=="sequential":
            left_edges=defaultdict(set); right_edges=defaultdict(set); refs=set()
            for row,target in ((info["left"],left_edges),(info["right"],right_edges)):
                for x,y,source in row:
                    target[key(x)].add(key(y)); refs.update(source)
            joined={(x,y) for x,mid in left_edges.items() for m in mid for y in right_edges[m]}
            owed=set(map(key,info["left_covered"]))-set(map(key,info["left_failed"]))
            ready={x for x in owed if left_edges[x] and all(m in set(map(key,info["right_covered"])) and
                   m not in set(map(key,info["right_failed"])) and right_edges[m] for m in left_edges[x])}
            verify(joined=={(key(x),key(y)) for x,y in info["successors"]} and ready==set(map(key,info["ready"])),
                   "Sequential proof dropped an intermediate observation or open branch")
            real_refs=set(sequence)&refs
            if public_read_set(real_refs,cutoff,sequence):
                state.record("P12","cross_time",identity)
                state.record("I14","enumerated_states",identity)
                if owed-ready:
                    state.record("I14","open_edge",identity)
        elif family=="orders" and op=="resumed_scan":
            old={(a,d):n for a,d,n in info["previous"]}
            current={(a,d):n for a,d,n in info["current"]}
            frozen=set(map(tuple,info["scope"]))
            verify(info["actual_reads"]==info["frozen_reads"] and
                   all(old.get(k)==current.get(k) for k in frozen),"Resumed a changed order scope")
            if any(old.get(k)!=current.get(k) for k in (old.keys()|current.keys())-frozen):
                state.record("P15","scoped_concurrent",identity)
        elif family=="orders" and op=="recall":
            event,checkpoint,ranked=order_read(info,state,identity,sequence,cutoff)
            order_versions[tuple((r["axis"],r["domain"]) for r in info["requests"])].append(
                (sequence[cutoff],event,checkpoint,ranked,identity))
        elif family=="transitions" and public_read_set(info["dependencies"],cutoff,sequence):
            transition(info,state,identity)
    for ref in join_changes:
        state.join_updates.update(checked_join_maintenance(ref,original,sequence))
    for ref in count_changes:
        body, _ = original(ref)
        update = body["count_update"]
        snapshots = {update["snapshot"]:checked_count_snapshot(body, required_version=dependency)}
        previous = update["before_snapshot"]
        if previous in count_snapshots:
            prior, prior_cutoff = original(update.get("before_operation") or count_snapshots[previous])
            verify(prior["count_update"]["snapshot"] == previous and public_read_set(prior["sources"], prior_cutoff, sequence),
                   "Grouped count predecessor does not seal the declared snapshot")
            snapshots[previous] = checked_count_snapshot(prior, required_version=dependency)
        state.count_updates[checked_count_changes(update,body["backend"],snapshots)]+=1
    for ref in output_changes:
        output = output_at(ref)
        previous = output["transition"]["operation"]
        outputs = {previous:output_at(previous)} if previous in count_outputs else {}
        state.count_updates[checked_count_output_change(output,outputs,operation_refs)]+=1
    state.query_costs = checked_query_costs(public,costs,original,state.query_actions,sequence,state.query_outputs,
                                           decoder_choices=state.decoder_choices)
    compute_transactions(rows,state,sequence)
    for versions in order_versions.values():
        ordered=sorted(versions,key=lambda r:r[0])
        for left,right in zip(ordered,ordered[1:]):
            if left[2]["versions"]!=right[2]["versions"]:
                state.record("P15","changed_domain",[left[4],right[4]])
                if not left[3] and right[3]:
                    state.record("P15","empty_then_added",[left[4],right[4]])


def record_query_consumers(public, state, event, prior, dec, check, pred):
    """Use only confirmed consumers of counts, guard joins and literal votes."""
    state.query_actions[event["before_ref"]] = (len(state.query_actions)+1,event["command_ref"])
    if dec.get("effect_declarations"):
        def joins(totals, deliveries):
            state.join_consumers.append(dict(event=event["event_id"],counts=dict(totals)))
            state.join_updates.update(totals)
            state.query_outputs.update((kind,event["before_ref"],op) for kind,op in deliveries if kind=="three_join")

        count_reads, count_adoptions = checked_count_consumers(public,dec,check,pred,event,prior,
                                                               on_distinction=state.distinction_uses.append,
                                                               on_joins=joins)
        for reader, read_ in count_reads:
            state.count_updates["ordinary_"+reader+"_read"]+=1
            state.query_outputs.add(("count_distinct",event["before_ref"],read_[-1]))
        if count_adoptions:
            state.count_updates["adopted_read"]+=len(count_adoptions)
    arb=dec.get("task_arbitration") or {}
    if arb.get("literal_comparisons") or arb.get("literal_routes"):
        from tests.bench.v14_computation_process import digest as wire_digest
        for vote, counted in arb["literal_comparisons"].items():
            state.query_outputs.add(("literal_batch",event["before_ref"],vote,wire_digest(counted)))
        for vote, attempt in arb.get("literal_routes", {}).items():
            if attempt["status"] != "delivered":
                state.query_outputs.add(("literal_batch",event["before_ref"],vote,wire_digest(attempt)))


def original_decision(public,state,event,prior,response,seen,dec,check,pred,report):
    identity=event["event_id"]
    action=event["action"]
    point={"event":identity,"before":event["before_ref"],"command":event["command_ref"]}
    req=read(public/"commands"/(event["command_ref"]+".json"))
    original=json.loads(req["request_body"])
    verify(json.loads(key(original))==original and json.loads(key(response))==response,"JSON round trip changed public data")
    state.record("I01","request_roundtrip",point)
    if (action["id"]!=6 and "x" not in original and "y" not in original and
            "x" not in action and "y" not in action):
        state.record("I01","absent",point)
    values=set(); protocol_values([original,response.get("action_input")],values,state,point)
    for tag in values:
        state.record("I01",tag,point)

    frames=response["frame"]; first=prior["frame"][-1]
    prior_regions=None
    coord=dec.get("coordinate_domain",{})
    if action["id"]==6:
        x,y=action["x"],action["y"]
        prior_regions=components(first)
        selected=prior_regions[1][prior_regions[0][x,y]]
        click=(check.get("public_relation_feedback") or {}).get("binding")
        if click and list(click["point"])==[x,y]:
            state.record("P20","click_support",dict(point,selected=len(selected)))
        if coord.get("protocol_points")==4096 and 0<=x<64 and 0<=y<64:
            state.record("P22","legal_points",point)
    facts, adopted=checked_query_contracts(dec,check,pred,event,prior,response,set(seen))
    record_query_consumers(public, state, event, prior, dec, check, pred)
    declarations={q.get("query_ref"):q for q in dec.get("effect_declarations",()) if q.get("query_ref")}
    current=(check.get("evidence") or {})
    if action["id"]==6 and facts:
        for fact in facts:
            footprint={(x,y) for x,y,_ in fact["support"]}
            if footprint.isdisjoint(selected):
                state.record("P20","remote_support",dict(point,query=fact["ref"]))
                if not any((x+dx,y+dy) in selected for x,y in footprint for dx,dy in ((1,0),(-1,0),(0,1),(0,-1))):
                    state.record("P19","nonadjacent",dict(point,query=fact["ref"]))
    classes={q["version"] for q in facts}
    if any(left["version"]!=right["version"] and left["status"]!=right["status"]
           and declarations[left["ref"]]["channel"]==declarations[right["ref"]]["channel"]
           for i,left in enumerate(facts) for right in facts[i+1:]):
        state.record("P19","competition",point)
    if len(classes)>1 and len({key(f["support"]) for f in facts})>1:
        state.record("P20","rival_roles",point)
    if facts and any(f["status"]=="refuted" for f in facts):
        state.record("P20","scoped_feedback",point)
    endpoint_windows=checked_endpoint_windows(dec,check,pred,event,prior,response,set(seen))
    if not prior["levels_completed"]:
        for window in endpoint_windows:
            if window["window"]!="indexed" or not window["first_frame_unchanged"]:
                continue
            at_window=dict(point,query=window["query"],phase=window["phase"])
            if window["outcome"]=="unresolved" and not window["observable"]:
                state.record("P21","no_change_pending",at_window)
            if window["outcome"]!="established" or not window["independent"] or not window["later_effect"]:
                continue
            for dimension in ("first_level","relation","delayed_observed"):
                state.record("P21",dimension,at_window)
            if any(other["window"] in ("final","recovery") and other["observable"] and other["independent"]
                   for other in endpoint_windows) or facts:
                state.record("P21","separate_windows",at_window)
    if len(frames)>1 and all(len(f)==len(first) and all(len(a)==len(b) for a,b in zip(f,first)) for f in frames):
        changed=[{(x,y) for y,row in enumerate(f) for x,c in enumerate(row) if c!=first[y][x]} for f in frames]
        if any(changed) and current and (current.get("ordered_frames") or current.get("frame_trace")):
            state.record("P19","ordered_motion",point)
        cells=set.union(*changed)
        if cells and len({first[y][x] for x,y in cells})>1 and facts:
            state.record("P19","multicolor",point)
    if facts and current.get("residual"):
        claimed={tuple(c[:2]) for q in current.get("effects",()) for c in q["changed"]}
        src=current.get("frames",[]); pair=[first,*frames]
        if len(src)==2 and all(isinstance(i,int) and -1<=i<len(frames) for i in src):
            a,b=(pair[i+1] for i in src)
            if len(a)==len(b) and len(a[0])==len(b[0]):
                changed={(x,y) for y,r in enumerate(a) for x,v in enumerate(r) if v!=b[y][x]}
                remaining=set(map(tuple,current["residual"]))
                if remaining and remaining<=changed and not remaining&claimed:
                    state.record("P19","residual",point)
    arb=dec.get("task_arbitration") or {}
    choice=arb.get("choice",{})
    settled=check.get("question_settlement") or {}
    contracts={q["question"]:q for q in dec.get("question_contracts",())}
    if choice.get("action")==action and contracts and choice.get("question") in contracts:
        state.record("P23","common_choice",point)
        if choice.get("control") and adopted:
            state.record("P23","control",point)
        rankings=arb.get("candidates",arb.get("ranking",[]))
        if any(p.get("source") in ("public_frontier","frontier","open_exploration") for p in rankings):
            state.record("P23","frontier",point)
        if any(p.get("ready") and (p.get("contrast") or p.get("separation",0)>0) for p in rankings):
            state.record("P23","experiment",point)
        ready=[p for p in rankings if p.get("ready") and p.get("question") in arb.get("ready",())]
        if (any(p["source"]=="frontier" for p in ready) and any(p["control"] for p in ready)
                and any(p.get("contrast") or p.get("separation",0)>0 for p in ready)
                and len({p["source"] for p in ready})>=3 and contracts[choice["question"]].get("action")==action):
            state.record("P23","competing_ready",point)
        answers=settled.get("questions",[])
        def receipt(ref):
            row=read(public/"events"/(ref+".json"))
            return row,public_response(public,row)
        def check_at(ref):
            return read(public/"checks"/(receipt(ref)[0]["command_ref"]+".json"))
        program_observations=any("program_binding" in c or "program_numeric" in c for c in contracts.values())
        construction_observations=any("construction_probe" in c for c in contracts.values())
        verified=checked_question_outcomes(dec,check,event,prior,response,endpoint_windows,facts,
            receipt=receipt if program_observations or construction_observations else None,prediction=pred,
            check_at=check_at if construction_observations else None,
            interface_confirmation=checked_program_interface_confirmation(public,event,dec,check))
        if len(contracts)>1 and set(contracts)==set(verified):
            state.record("P23","shared_settlement",point)
        if any(q.get("reason")=="distinguished_predictions" and len(q.get("queries",[]))>=2 for q in answers):
            for gate,tag in (("P18","distinction"),("P19","distinction"),("P20","selected_distinction")):
                if facts and any(f["ref"] in q.get("queries",[]) for f in facts for q in answers):
                    state.record(gate,tag,point)

    if proof:=dec.get("resource_constraint_proof"):
        from tests.bench.check_v14_process import check_resource
        results=[check_resource(proof.get(k),event) for k in ("feasible","counterexample")]
        for verdict in filter(None,results):
            if verdict in ("sat","unsat","unknown"):
                state.record("I11",verdict,point)
        if proof.get("status")=="empty_premise" and results[0]=="unsat":
            state.record("I11","empty_premise",point)
        if any(results) and dec.get("public_relation_task"):
            state.record("I04","live_consumer",point)
    if proof:=(dec.get("factor_role_proof") or dec.get("role_factor_proof")):
        reads=proof.get("source_reads") or [proof.get("receipt")]
        if public_read_set(reads,event["before_ref"],seen):
            if proof.get("domain_status") in ("empty_scope","nonempty"):
                state.record("I05","legal_domain",point)
            if proof.get("domain_status")=="empty_scope" and proof.get("value") is None:
                state.record("I05","empty",point)
            if dec.get("public_relation_task") and proof.get("execution_status")=="completed":
                state.record("I06","actual_consumer",point)
    rel=check.get("relation_policy_feedback") or {}
    policy=dec.get("relation_policy") or {}
    settled_scope=rel.get("claim_scope",{})
    if keep:=settled_scope.get("event"):
        verify(keep==identity and settled_scope["action"]==action and settled_scope["definition"]==policy["definition"],
               "Policy settlement differs from frozen strategy and command")
        status=settled_scope["claim"]
        if status=="unresolved":
            verify(rel["result"] in ("confirmed_waiting_observation","stopped_at_terminal","stopped_at_public_advance"),
                   "Missing policy observation withdrew an instance")
        if rel["result"]=="waiting_for_preparation":
            verify(status=="established" and rel["preparation"]["action"] not in response["available_actions"],
                   "An established step was confused with the next unavailable command")
        if identity not in policy.get("training",()) and policy.get("training") and set(policy["training"]) <= set(seen):
            state.record("I12","heldout",point)
        for branch in rel.get("branches",()):
            if branch["control"]=="branch":
                state.record("I12","branch",point)
            elif branch["control"]=="repeat" and isinstance(branch.get("iteration"),int):
                state.record("I12","loop",point)
    return {p.get("source") for p in arb.get("candidates",arb.get("ranking",())) if isinstance(p,dict)}


def select_frozen_offer(offers, frozen, index, *, priority=(), compatible=False, arbitration=None, check_report=False):
    return frozen_offer_ranking(offers, frozen, index, priority=priority, compatible=compatible,
                                arbitration=arbitration, check_report=check_report)[0]


def circuit_dispatch_changed(decision):
    """Recompute the actual winning command and the one after removing only circuit proposals."""
    arb = decision.get("task_arbitration") or {}
    trial = decision.get("circuit_experiment") or {}
    if not trial or "service_index" not in arb:
        return False
    offers = [p for p in arb["candidates"] if p["ready"]]
    compatible = arb.get("service_vote_version") == 1
    frozen = set(arb["ranking_ready"] if compatible else arb["ready"])
    priority=frozen_history_priority(arb)
    choice = select_frozen_offer(offers, frozen, arb["service_index"],priority=priority,compatible=compatible,
                                 arbitration=arb,check_report=True)
    verify(choice == arb["choice"] and choice["action"] == decision["action"] == trial["action"],
           "Circuit experiment does not match the actual arbitration winner")
    if not any(p["source"] == "circuit" and p["action"] == choice["action"] and
               p["question"] in frozen and p["question"] in arb["served"] for p in offers):
        return False
    remaining = [p for p in offers if p["source"] != "circuit"]
    questions = {p["question"] for p in remaining}
    alternate = select_frozen_offer(remaining, (frozen & questions) or questions, arb["service_index"],
                                    priority=priority,compatible=compatible,arbitration=arb)
    from scripts.v21_source_routes import alternative
    alternate = alternative(arb, "circuit", alternate)
    if "without_circuit" in trial:
        verify(alternate["action"] == trial["without_circuit"], "Removing the circuit reproduces a different recorded alternative")
    return alternate["action"] != choice["action"]


class Fairness:
    def __init__(self):
        self.round_number=0
        self.remaining={}
        self.service_receipts=set()
        self.phase_sources=[]
        self.metered_dispatches=set()
        self.blocked=set()
        self.endpoint_pending={}
        self.history_pending=set()
        self.branch_prefix={}
        self.ordered_prefix=None

    def endpoint_blockers(self, candidates, current):
        blockers = {q: "endpoint_binding_or_models_unavailable" for q in self.endpoint_pending.keys() - current}
        for offer in candidates:
            if offer["source"] != "endpoint":
                continue
            obligation = offer["subject"][4] or {}
            if "endpoint_variable" not in obligation:
                continue
            question = offer["question"]
            attempt = semantic_digest([obligation["context"], obligation["models"]])
            waiting = self.endpoint_pending.get(question) == attempt
            bound = offer.get("endpoint_ready", True)
            verify(offer["ready"] is (bound and not waiting), "Endpoint readiness differs from its frozen pending observation")
            if waiting:
                blockers[question] = "unchanged_endpoint_evidence"
            elif not bound:
                blockers[question] = "endpoint_binding_or_models_unavailable"
        return blockers

    def consume(self,event,decision,check,state,projected_continuations=(),*,motion_priority=None,prediction=None):
        arb=decision.get("task_arbitration") or {}
        claims=decision.get("question_contracts")
        settlement=check.get("question_settlement") or {}
        confirmed=(event.get("completion")=="confirmed" and event.get("event_id") is not None and
                   settlement.get("event")==event["event_id"])
        if arb.get("experiment_deadline_version")==1:
            verify(claims is not None and "comparison_scope" in arb["choice"] and confirmed and
                   event["event_id"] not in self.service_receipts and type(arb.get("service_index")) is int and
                   arb["service_index"]==len(self.service_receipts),
                   "Experiment rotation lost a confirmed service receipt or changed its order")
        # Isolated coverage receipts advance the same service clock even
        # when their own dispatch has no experimental comparison.
        if confirmed:
            self.service_receipts.add(event["event_id"])
        if claims is None or "service_index" not in arb or "comparison_scope" not in arb["choice"]:
            verify("motion_priority" not in decision, "A service priority was recorded outside a round")
            return
        candidates=arb.get("candidates",arb.get("ranking",[]))
        offers=[p for p in candidates if p["ready"]]
        current={p["question"]:p for p in offers}
        frozen=set(arb["ready"]); parked=set(arb["blocked"])
        active=self.remaining.keys() & current.keys()
        endpoint = self.endpoint_blockers(candidates,current.keys()) if "endpoint_blocked" in arb else {}
        verify(arb.get("endpoint_blocked",{}) == endpoint, "A parked endpoint question lost its original observation")
        resumed = self.blocked | (self.endpoint_pending.keys() if "endpoint_blocked" in arb else set())
        expected=(active | (resumed & current.keys())) if active else set(current)
        priority=frozen_history_priority(arb)
        if "history_continuations" in arb:
            observed={q for q in self.history_pending & current.keys() if prospective_history_offer(current[q]).get("continuation")}
            verify(observed==set(arb["history_continuations"]), "History continuation lost its previous confirmed question")
        continued=set(projected_continuations)
        for p in offers:
            if p["source"]=="relation" and p["reason"]=="test_conditional_history":
                from scripts.v19_conditional_history import paid_history_continuation
                if paid_history_continuation(p["subject"][-1],event["before_ref"]):
                    continued.add(p["question"])
            if p["source"]=="relation" and p["reason"] in ("complete_preparation","complete_reversed_preparation"):
                plan=p["subject"][4] or {}
                if "trial" in plan:
                    verify(self.ordered_prefix==(event["before_ref"],plan["trial"],plan["first"],p["action"]) and
                           plan["event"]==plan["before"]==event["before_ref"] and plan["step"]==2 and
                           plan["next"]==p["action"] and plan["trial"]["reverse"]==(p["reason"]=="complete_reversed_preparation"),
                           "An ordered continuation lacks the actual first intervention")
                    continued.add(p["question"])
            if arb.get("action_comparison_version")==3 and "receipt_goal" in p:
                verify(p==arb["baseline"] and p["source"]=="base" and p["control"] and p.get("model_outputs"),
                       "A receipt-backed continuation lost its controlling baseline")
                continued.add(p["question"])
            capability=p.get("capability")
            if capability and capability["previous"] is not None:
                from scripts.v18_effect_route import operation_and_action

                verify(capability["previous"]==event["before_ref"] and p["source"]=="public_goal" and
                       (p["reason"], p["action"]) == operation_and_action(capability),
                       "A prepared experiment lost its confirmed predecessor or command")
                continued.add(p["question"])
            learned=p.get("goal_continuation")
            if learned is not None:
                original=(decision.get("public_goal_recheck") or {}).get("link", {})
                verify(learned.get("previous")==original.get("event")==event["before_ref"] and
                       learned.get("root_command")==original.get("root_command") and original.get("status")=="supported" and
                       p["source"]=="public_goal" and p["action"]==original.get("next_action"),
                       "Public goal continuation lacks its confirmed preparation")
                continued.add(p["question"])
            prep=p.get("frontier_preparation") or {}
            terminal=p.get("prepared_residual_omission") or {}
            target=prep if "policy_sha256" in prep else terminal
            if "policy_sha256" not in target or not target["executed"]:
                continue
            scope=prep["question"]["residual"]["scope"] if target is prep else terminal["scope"]
            previous=self.branch_prefix.get((scope,target["policy_sha256"]))
            verify(previous is not None and previous[0]==target["executed"] and
                   previous[0][-1]==event["before_ref"] and
                   (target is terminal or previous[1]==prep["node"]),
                   "Residual branch continuation lacks its previous confirmed question")
            continued.add(p["question"])
        expected.update(arb.get("history_continuations", ()))
        if arb.get("action_comparison_version")==3:
            expected.update(p["question"] for p in offers if p["control"] and
                            (p.get("root_consequence") or {}).get("guaranteed") is not None and
                            p["root_consequence"]["guaranteed"] < arb["remaining_actions"])
        from scripts.v21_motion_priority import priority_view
        if motion_priority is not None:
            motion_priority.observe(event, decision, prediction, self, continued)
        scheduling = priority_view(self, decision)
        if (decision.get("adjacent_effect") or {}).get("version", 0) >= 2:
            from scripts.v21_common_actions import controls_without_proposal, verify_selection
            verify_selection(decision, event)
            controls_without_proposal(arb, scheduling, continued)
        if decision.get("source_route_version") or "source_replay" in arb:
            from scripts.v21_source_routes import check_readers, check_source_routes, phase_comparison
            phase = decision.get("phase_route_version", 0) == 1
            checked = check_source_routes(arb, scheduling, continued,
                                          enabled=decision.get("source_route_version") == 1, phase=phase)
            comparison = phase_comparison(arb, scheduling, continued, checked, sealed=phase)
            if comparison is not None:
                self.phase_sources.append(dict(command=event["command_ref"], event=event["event_id"], **comparison))
            check_readers(decision)
        if decision.get("information_route_version") or "circuit_routes" in arb:
            from scripts.v21_information_routes import check_routes as check_information_routes
            check_information_routes(arb, scheduling, continued, enabled=decision.get("information_route_version") == 1)
        if decision.get("metered_motion_version") == 1:
            from scripts.v21_control_service import REVISIT
            visual = {p["question"] for p in offers if "visual_continuation" in p}
            if (not arb.get("history_continuations") and continued <= visual and
                    not any(p["question"] in (expected | continued) and (p["source"] == "repeat_confirmation"
                            or (p["control"] and "metered_offer" not in p)) for p in offers)):
                continued.update(p["question"] for p in offers if p["control"] and p["reason"] == REVISIT
                                 and "metered_offer" in p and
                                 (p["question"], p["control_use"]["scope"]) not in scheduling.metered_dispatches)
            from scripts.v21_motion_experiments import experiment_questions
            continued.update(experiment_questions(offers, decision.get("motion_experiment_version") in (1, 2),
                                                  expected, continued, visual, arb.get("history_continuations")))
            chosen = arb["choice"]
            if confirmed and chosen["control"] and "metered_offer" in chosen:
                self.metered_dispatches.add((chosen["question"], chosen["control_use"]["scope"]))
        from scripts.v19_context import revision_continuations
        continued.update(revision_continuations(offers, expected | continued, arb.get("revision_service_version", 1)))
        verify(continued==set(arb.get("branch_continuations",())), "A verified branch continuation lost its service slot")
        expected.update(continued)
        early_allowed=not (continued or arb.get("history_continuations") or any(
            p["question"] in expected and (p["control"] or p["source"] == "repeat_confirmation") for p in offers))
        if early_allowed:
            expected.update(p["question"] for p in offers if "endpoint_repetition" in p or "common_probe" in p
                            or (p.get("generated_probe") or {}).get("fresh") is True)
            expected.update(p["question"] for p in offers if "operational_probe" in p
                            and p["operational_probe"]["priority"][0] == 1)
        else:
            expected.difference_update(p["question"] for p in offers if p["source"] == "operational")
        if "permutation_route" in arb:
            from scripts.v21_permutation_routes import check_routes
            check_routes(arb, offers, expected, active)
        if early_allowed:
            expected.update(p["question"] for p in offers if
                            (p.get("permutation_probe") or {}).get("purpose") in ("test_composition", "seek_uncovered_site"))
        expected.update(arb.get("history_starts", ()))
        expected.update(priority)
        aliases=[p for p in offers if "scientific_question" in p]
        def vote_domain(p):
            return p["scientific_question"], p["comparison_scope"], offer_merit(p)
        active_votes={vote_domain(p) for p in aliases if p["question"] in expected}
        expected_ranked=expected | {p["question"] for p in aliases if vote_domain(p) in active_votes}
        from scripts.v21_operator_monitor import reopen
        from scripts.v21_slot_probes import slot_reopen
        rebound=slot_reopen(arb,offers,expected_ranked,priority,active)
        comparison=arb.get("comparison") or {}
        verify(rebound==(comparison.get("slot_experiment") or {}).get("reopened",[]),
               "A displaced object experiment lost the original round")
        pulse=[] if rebound else slot_reopen(arb,offers,expected_ranked,priority,active,repaint=True)
        verify(pulse==(comparison.get("pulse_experiment") or {}).get("reopened",[]),
               "A repaint test changed the protected service domain")
        added=[] if rebound or pulse else reopen(arb,offers,expected_ranked,priority,active)
        from scripts.v21_reopening import checked_release
        checked_release(arb,expected_ranked,priority,active,rebound,pulse,added)
        expected_ranked.update(pulse)
        expected.update(pulse)
        expected_ranked.update(rebound)
        expected.update(rebound)
        experiment=comparison.get("operator_experiment")
        verify(bool(added)==(experiment is not None) and (not added or experiment["reopened"]==added),
               "Operator experiment changed the paid service round or displaced a protected question")
        expected_ranked.update(added)
        expected.update(added)
        if decision.get("unclaimed_version", 0) >= 3 and "isolated_probe" not in decision:
            companions = {p["question"] for p in offers if "observation_probe" in p
                          and p["action"] == event["action"]} - expected_ranked
            verify(sorted(companions) == arb.get("observation_companions") and companions <= set(arb["served"]),
                   "A passive reader changed the actual ranking or lost the paid command")
            expected.update(companions)
        if decision.get("regulation_experiment_version") == 1:
            expected.update(p["question"] for p in offers if "regulation_probe" in p and p["action"] == event["action"])
        search = decision.get("search_experiment") or {}
        revision = search.get("revision") or {}
        if (revision.get("admission") or {}).get("companion"):
            from scripts.v22_revision_trials import companion as revision_companion
            matches = [p for p in offers if "revision_probe" in p and p["action"] == event["action"]]
            question = revision["admission"]["question"]
            verify(revision_companion(revision, arb) and len(matches) == 1 and
                   matches[0]["question"] == question and not matches[0]["control"] and
                   question not in expected_ranked, "Invalid passive revision receipt")
            expected.add(question)
        if "companion" in search:
            from scripts.v22_search_experiments import passive_search
            matches = [p for p in offers if "search_probe" in p and p["action"] == event["action"]]
            verify(passive_search(search, arb) and len(matches) == 1
                   and matches[0]["question"] == search["question"] and not matches[0]["control"]
                   and search["question"] not in expected_ranked, "Invalid passive search receipt")
            expected.add(search["question"])
        route = decision.get("generated_route") or {}
        if "companion" in route:
            from scripts.v22_generated_routes import companion
            if companion(route, arb):
                readings = [p for p in offers if "generated_probe" in p and p["action"] == event["action"]]
                verify(len(readings) == 1 and readings[0]["generated_probe"]["kind"] == "experiment"
                       and readings[0]["question"] == route["question"] and route["question"] not in expected_ranked
                       and not readings[0]["control"], "A passive generated experiment claimed an active vote")
                expected.add(route["question"])
        expected.update(arb.get("shared_context_questions",()))
        expected.update(arb.get("program_binding_questions",()))
        phase = arb.get("phase_companion")
        if phase is not None:
            question = phase["question"]
            verify(phase["source"]=="relation" and phase["reason"]=="test_phase_response" and
                   phase["action"]==event["action"] and question in arb["served"] and question not in expected_ranked,
                   "A companion phase read claimed a dispatch vote")
            expected.add(question)
        shared={p["question"] for p in candidates if p.get("repair_probe") and p["action"]==arb["choice"]["action"]}
        verify(shared==set(arb.get("repair_questions",())), "Selected action omitted an available open revision reading")
        expected.update(shared)
        readers={p["question"] for p in offers if p.get("role_binding_probe")
                 and (p.get("control_use") or {}).get("mode")=="adopt" and p["action"]==arb["choice"]["action"]}
        verify(readers==set(arb.get("shared_role_controls",())) and readers<=set(arb["served"]),
               "Selected action omitted a valid motion-role reader")
        active_votes={vote_domain(p) for p in aliases if p["question"] in expected}
        expected.update(p["question"] for p in aliases if vote_domain(p) in active_votes)
        control = {p["question"]:p["control_request"] for p in candidates if "control_request" in p and p["question"] not in current}
        verify(arb.get("control_blocked",{})==control, "Missing control evidence lost its original owner or wake scope")
        for q,e in control.items():
            verify(e["owner"] in ("program","public_goal") and e["wake"]=="recheck_bound_control_proof" and
                   e["original"]==q and any(p["question"]==q and p["source"]==e["owner"] and
                   p["subject"]==e["subject"] and not p["ready"] and not p["control"] for p in candidates),
                   "A blocked control use claims a dispatchable contract")
        repairs={p["question"]:p["repair_request"] for p in candidates if p["source"]=="open_repair" and not p["ready"]}
        verify(arb.get("repair_blocked",{})==repairs, "Open revision lost its blocked binding or original scope")
        retired={p["question"] for p in candidates if "control_refutation" in p and p["question"] not in current}
        verify(retired==set(arb.get("retired_controls",())), "A retired control stayed available to the service round")
        expected_parked = (self.remaining.keys() - current.keys() - retired) | endpoint.keys() | control.keys() | repairs.keys()
        compatible = arb.get("service_vote_version") == 1
        if compatible:
            selected = arb["choice"]
            group = [p for p in offers if p["action"] == selected["action"]]
            expected.update(planning_service(group, selected, expected_ranked))
        verify(parked==expected_parked and expected==frozen,
               "A ready scientific question or a parked obligation disappeared")
        if retired or compatible:
            verify(expected_ranked==set(arb.get("ranking_ready",())), "The refutation round changed its competing questions")
        ranked = expected_ranked if retired or compatible else frozen
        if arb.get("coverage_service_version") == 1:
            ready_offers = [p for p in offers if p["question"] in ranked]
            coverage_start = (not active and not continued and not arb.get("spatial_starts") and
                              not arb.get("history_continuations") and not arb.get("history_starts") and
                              not any(p["control"] for p in ready_offers) and
                              any(p["unvisited"] and p["unit"] == "public_coverage" for p in ready_offers))
            verify(arb.get("coverage_start") is coverage_start,
                   "New-round public coverage changed a committed observation or lost the unvisited command")
        choice = select_frozen_offer(offers,ranked,arb["service_index"],priority=priority,compatible=compatible,
                                     arbitration=arb,check_report=True)
        verify(choice==arb["choice"] and choice["action"]==event["action"],
               "The stored eligible alternatives select another public command")
        point={"event":event["event_id"],"winner":choice["question"],"round":arb["round"]}
        for q,row in self.remaining.items():
            if q in parked:
                if row["source"]=="frontier" and row["reason"]=="distinguish_public_frontier":
                    state.record("P22","blocked",dict(point,question=q))
            elif q in frozen and current[q]["subject"]==row["subject"] and current[q]["source"]==row["source"]:
                state.record("P23","unchosen_retained",dict(point,unchosen=q))
        self.blocked.update(parked)
        self.blocked.difference_update(frozen)
        self.blocked.difference_update(retired)
        settled=settlement
        serve=set(arb["served"])
        if claims and {r["question"] for r in claims}==serve and {r["question"] for r in settled.get("questions",())}==serve:
            verify(all(r["action"]==event["action"] and r["before_ref"]==event["before_ref"] for r in claims),
                   "A served question substituted its public command or prefix")
        policies={c["question"]:c["frontier_preparation"] for c in claims if "frontier_preparation" in c
                  and "policy_sha256" in c["frontier_preparation"]}
        self.branch_prefix={}
        self.ordered_prefix=None
        task=decision.get("public_relation_task") or {}
        order=task["obligation"] if task.get("intent") in ("establish_preparation","reverse_preparation") else {}
        for row in settled.get("questions",()):
            q=row.get("public_query") or {}
            if (q.get("kind")=="ordered_control" and q["step"]==1 and row["reason"]=="ordered_input_observed"
                    and q["trial"]==order.get("trial") and order["first"]==event["action"]):
                self.ordered_prefix=(event["event_id"],q["trial"],order["first"],order["next"])
            answer=row.get("frontier_preparation_answer") or {}
            if row["question"] in policies and answer.get("status")=="confirmed":
                proof=policies[row["question"]]
                key=(proof["question"]["residual"]["scope"],proof["policy_sha256"])
                self.branch_prefix[key]=([*proof["executed"],event["event_id"]],answer["next_node"])
            if row["source"]=="endpoint" and row["status"]=="pending" and (observation:=row.get("observation")):
                self.endpoint_pending[row["question"]]=observation["attempt"]
            elif row["status"]=="resolved":
                self.endpoint_pending.pop(row["question"],None)
            if row["source"]=="relation":
                if row["status"]=="pending" and row["reason"]=="awaiting_next_input":
                    self.history_pending.add(row["question"])
                else:
                    self.history_pending.discard(row["question"])
        self.round_number += int(not active)
        self.remaining={q:current[q] for q in frozen-serve}


def public_context(response):
    frame=response["frame"][-1]
    digest=sha256(bytes(row[x] for x in range(len(frame[0])) for row in frame)).hexdigest()
    return semantic_digest([response["levels_completed"],[len(frame),len(frame[0])],digest,sorted(response["available_actions"])])


def public_receipt(response):
    middle=[]
    for f in response["frame"][:-1]:
        digest=sha256(bytes(row[x] for x in range(len(f[0])) for row in f)).hexdigest()
        middle.append([[len(f),len(f[0])],digest])
    return semantic_digest([public_context(response),middle])


def checked_confirmed_action_domain(available, action, visited, coverage):
    known = {tuple(action)} | set(visited or ())
    valid = all(a in available and (0 <= x < 64 and 0 <= y < 64 if a == 6 else (x, y) == (-1, -1))
                for a, x, y in known)
    rows = []
    for action_id in available:
        legal = 4096 if action_id == 6 else 1
        confirmed = sum(a == action_id for a, _, _ in known)
        rows.append(dict(id=action_id, legal=legal, confirmed=confirmed,
                         unvisited=None if visited is None else legal-confirmed))
    expected = dict(version=1, scope="current_confirmation" if visited is None else "frozen_context_and_history",
                    confirmed_key=action, actions=rows)
    receives_clicks = any(r["id"] == 6 and r["unvisited"] for r in rows)
    verify(valid and coverage["domain"]["confirmed_actions"] == expected
           and ("unprobed_click_coordinates" in coverage["obligations"]) == receives_clicks,
           "Ordinary action coverage differs from the original complete commands")


class CoverageHistory:
    def __init__(self):
        self.rows={}
        self.previous=None
        self.contexts=defaultdict(list)

    def suffix(self, ref, scope):
        history, reads = [],[]
        for _ in range(scope["width"]):
            if ref is None:
                break
            prior,action,receipt=self.rows[ref]
            history.append([action,receipt] if scope["receipts"] else action)
            reads.append(ref)
            ref=prior
        return history[::-1],reads[::-1]

    def consume(self,event,dec,check,prior,after,state=None):
        ref=event["event_id"]
        action=event["action"]
        action_key=[action["id"],action.get("x",-1),action.get("y",-1)]
        context=public_context(prior)
        available=sorted(prior["available_actions"])
        frozen=dec.get("context_coverage")
        final=((check.get("coverage") or {}).get("domain") or {}).get("context_coverage")
        gain=None
        visited=None
        if frozen is not None:
            history=frozen["history"]; scope=history["scope"]
            verify(isinstance(scope["width"],int) and scope["width"]>=0 and isinstance(scope["receipts"],bool),
                   "Invalid frozen context history")
            values,read_refs=self.suffix(self.previous,scope)
            verify((frozen["context"],frozen["level"],frozen["available"])==(context,prior["levels_completed"],available)
                   and history["value"]==values and history["reads"]==read_refs and history["definition"]==
                   semantic_digest(["public_pre_action_suffix",context,scope["width"],scope["receipts"]]),
                   "Coverage context and history differ from the original prefix")
            visited={}
            for old in self.contexts[context]:
                parent,key_,_=self.rows[old]
                old_history,_=self.suffix(parent,scope)
                if old_history==values:
                    visited.setdefault(tuple(key_),old)
            actual=[{"key":list(k),"event":v} for k,v in sorted(visited.items())]
            domain=sum(4096 if a==6 else 1 for a in available)
            def untested():
                for a in available:
                    if a!=6 and (a,-1,-1) not in visited:
                        return [a,-1,-1]
                if 6 in available:
                    for n in range(4096):
                        x=sum(((n>>(2*i+1))&1)<<(5-i) for i in range(6))
                        y=sum(((n>>(2*i))&1)<<(5-i) for i in range(6))
                        if (6,x,y) not in visited:
                            return [6,x,y]
                return None
            verify((frozen["previous"],frozen["domain"],frozen["unvisited"],frozen["next_unvisited"])==
                   (actual,domain,domain-len(actual),untested()),"Visited or open parameters escaped their history domain")
            fresh=tuple(action_key) not in visited
            if fresh:
                gain=dict(event=ref,before=event["before_ref"],context=context,history=dict(
                    definition=history["definition"],value=values,reads=read_refs,scope=scope),action=action_key,
                    outcome=dict(context=public_context(after),state=after["state"],
                                 advanced=after["levels_completed"]>prior["levels_completed"]),
                    consumer="frontier_untried")
            if final is not None:
                verify(all(final[k]==v for k,v in frozen.items()) and final["confirmed_key"]==action_key and
                       final["event"]==ref and final["new_binding"]==fresh and final["remaining"]==domain-len(actual)-fresh,
                       "Incorrect confirmed coverage settlement")
            if final is not None and state is not None:
                state.record("P22","resume_cursor",ref)
                if domain>len(actual):
                    state.record("P22","untested",ref)
                if actual:
                    state.record("P22","visited",ref)
                if not self.rows and not dec.get("effect_declarations") and not dec.get("program") and not dec.get("goal"):
                    state.record("P22","initial_frontier",ref)
                if 6 in available:
                    state.record("P22","legal_points",ref)

        if dec.get("action_domain_coverage_version") == 1:
            checked_confirmed_action_domain(available, action_key, visited, check["coverage"])

        if dec.get("coverage_predecessor_version") == 1:
            from scripts.v14_public_prefix import continuous_history
            relation = check["public_relation_feedback"]
            parent = None if action["id"] == 7 else self.previous
            verify(frozen is not None and final is not None and ref not in self.rows and
                   (self.previous is None or event["before_ref"] == self.previous) and
                   relation["coverage_prior"] == self.previous and relation["prior"] == parent and
                   relation["before"] == event["before_ref"] and relation["event"] == ref,
                   "Coverage and causal history do not match the pre-action receipt")
            continuous = continuous_history(event, prior, after)
        else:
            continuous = after["levels_completed"] <= prior["levels_completed"]
        self.rows[ref]=(self.previous,action_key,public_receipt(after))
        self.contexts[context].append(ref)
        self.previous=ref if continuous else None
        return gain


def build_evidence(public,state):
    import tomllib
    root=Path(__file__).resolve().parents[2]
    manifest=tomllib.loads((root/"julia/TddESCat/Manifest.toml").read_text())
    direct=tomllib.loads((root/"julia/TddESCat/Project.toml").read_text())["deps"]
    deps=manifest["deps"]
    for name,dimension in (("JSON","locked_json"),("Compose","locked_compose")):
        item=deps.get(name,[])
        if len(item)==1 and item[0].get("git-tree-sha1") and item[0].get("version"):
            state.record("I01",dimension,{"package":name,"version":item[0]["version"],"tree":item[0]["git-tree-sha1"]})
    pins=tomllib.loads((root/"config/sources.lock.toml").read_text())["source"]
    for pin in pins:
        package=pin["name"]
        if pin["kind"]=="julia":
            matched=deps.get(package,[])
            verify(len(matched)==1 and matched[0]["version"]==pin["version"] and
                   matched[0]["git-tree-sha1"]==pin["tree_sha1"],"Julia manifest differs from pinned source "+package)
        if pin["kind"]=="vendored" and package=="atddc":
            from scripts.check_sources import rust_build_digest
            path=root/pin["local_path"]
            if rust_build_digest(path)==pin["build_sha256"] and (path/pin["license_path"]).is_file():
                state.record("I05","author_source",{"archive":pin["archive_sha256"],"build":pin["build_sha256"]})
    if len(deps.get("Galley",[]))==1 and "Finch" not in direct and "Finch" not in deps:
        galley_pin=next(p for p in pins if p["name"]=="Galley")
        state.record("I02","internal_finch",{"tree":galley_pin["tree_sha1"],"standalone_finch_in_manifest":False})
    machine=public/"manifest.json"
    if not machine.is_file():
        return
    m=read(machine)
    identity=public/"source-identity.json"
    build=read(identity).get("learning_build",{}) if identity.is_file() else m.get("learning_build",{})
    if not isinstance(build,dict):
        return
    from tddesc_tools.suite import learning_source_digest
    if build.get("source_sha256")==learning_source_digest(root):
        state.record("I02","source",{"sha256":build["source_sha256"]})
        from scripts.check_sources import build_digest, rust_build_digest
        vendored=[pin for pin in pins if "local_path" in pin]
        if vendored and all((root/pin["local_path"]/pin["license_path"]).is_file() and
                (rust_build_digest(root/pin["local_path"]) if pin["kind"]=="vendored" else
                 build_digest(root/pin["local_path"],"Project.toml",pin["license_path"]))==pin["build_sha256"]
                for pin in vendored):
            state.record("I02","license",{p["name"]:p["license"] for p in vendored})
        if (root/"Cargo.lock").is_file() and all((root/p).is_file() for p in ("julia/TddESCat/Manifest.toml","python/uv.lock")):
            state.record("I02","locks",{"build":build["source_sha256"]})
    factor=root/"target/release/factor-kernel"
    if factor.is_file() and sha256(factor.read_bytes()).hexdigest()==build.get("factor_kernel"):
        for gate,tag in (("I02","binary"),("I05","native_build"),("P17","native_build")):
            state.record(gate,tag,{"factor_sha256":build["factor_kernel"]})


class ActionDomains:
    """Candidate completeness is checked in each actual pre-action context before any union."""
    def __init__(self):
        self.contexts = []

    def consume(self, event, prior, decision, check, state):
        visible = prior["available_actions"]
        verify(all(type(i) is int and 1 <= i <= 7 for i in visible) and len(set(visible)) == len(visible),
               "Invalid original public action domain")
        offered = set()
        for item in decision.get("candidates", ()):
            action = item["action"]
            identifier = action["id"]
            verify(type(identifier) is int and identifier in visible, "Candidate uses an unavailable public action")
            if identifier == 6:
                verify(set(action) == {"id", "x", "y"} and all(type(action[k]) is int and 0 <= action[k] < 64
                        for k in ("x", "y")), "Candidate click is outside the public parameter domain")
            else:
                verify(set(action) == {"id"}, "Ordinary action has undeclared parameters")
            offered.add((identifier, action.get("x"), action.get("y")))
        ids = sorted({key[0] for key in offered})
        sent = event["action"]
        choice = (sent["id"], sent.get("x"), sent.get("y"))
        visited = choice in offered
        contract = decision.get("context_coverage") or {}
        settled = ((check.get("coverage") or {}).get("domain") or {}).get("context_coverage") or {}
        complete = (visited and sorted(visible) == ids and contract.get("available") == sorted(visible)
                    and contract.get("domain") == sum(4096 if i == 6 else 1 for i in visible)
                    and settled.get("event") == event["event_id"])
        point = {"event":event["event_id"], "before":event["before_ref"], "command":event["command_ref"],
                 "guid":prior["guid"], "available":sorted(visible), "offered":ids,
                 "action":sent, "witnessed_domain":complete}
        self.contexts.append(point)
        if visited:
            state.record("P22", "visited", point)
        if sent["id"] == 6 and decision.get("coordinate_domain", {}).get("protocol_points") == 4096 and complete:
            state.record("P22", "legal_points", point)

    def finish(self, state):
        ids = sorted({i for point in self.contexts if point["witnessed_domain"] for i in point["available"]})
        if ids == list(range(1, 8)) and all(point["witnessed_domain"] for point in self.contexts):
            state.record("P22", "direct_1_7", ids)


def p24_continuation_failures(report):
    """Audit a triggered immediate-use obligation when its next receipt exists."""
    withdrawn={(r["counterexample"],r["old_query"]) for r in report["P24_scope_withdrawals"]}
    used={(r["counterexample"],r["old_query"],r["confirmed_successor"]) for r in report["P24_confirmed_revisions"]}
    ledger=report["obligation_ledger"]
    failures=[]
    for event,following in zip(ledger,ledger[1:]):
        if event["event"]!=following["before"]:
            continue
        rejected={q["ref"] for q in event["verified_ports"] if q["adopted"] and q["status"]=="refuted"}
        if not rejected:
            continue
        source,next_event=event["event"],following["event"]
        missing=sorted(q for q in rejected if (source,q) not in withdrawn)
        if missing:
            failures.append(dict(event=source,following=next_event,queries=missing,reason="adopted_scope_not_withdrawn"))
        if not any((source,q,next_event) in used for q in rejected):
            reason="confirmed_action_repeated" if following["action"]==event["action"] else "missing_revised_use"
            failures.append(dict(event=source,following=next_event,queries=sorted(rejected),reason=reason))
    return failures


def observe(public, *, audited=None):
    public=Path(public)
    source=read(public/"arc-source.json")
    root=Path(__file__).resolve().parents[2]
    frozen=read(root/"config/official-public25-sources.json")
    game=source["game_id"]; pin=frozen["games"][game]
    verify(source["environment"]=="official_offline_http" and source["catalog_sha256"]==frozen["catalog_sha256"]
           and source["game_source_sha256"]==pin["source_sha256"] and source["metadata_sha256"]==pin["metadata_sha256"],
           "Process evidence does not identify the pinned original public edition")
    from scripts.v14_public_validation import audit_game
    from tests.bench.v14_residual_process import inspect_action as inspect_residuals
    report=audited if audited is not None else audit_game(public,game)
    verify(report["game_id"]==game,"Different game in public process report")
    replay_file=public/"replay.json"
    replay={row["event_id"]:row for row in read(replay_file)["applied_events"]} if replay_file.is_file() else {}
    seq={}; state=Evidence(); previous=None; prior=None; prior_ref=None
    contexts=CoverageHistory()
    domains=ActionDomains()
    fairness=Fairness()
    projected_continuations=defaultdict(set)
    for field in ("projected_distinction_continuations","visual_continuations"):
        for row in report.get(field, ()):
            projected_continuations[row["event"]].add(row["question"])
    for ref in report["event_ids"]:
        event=read(public/"events"/(ref+".json")); check_command_binding(public,event,game)
        verify(event["event_id"]==ref and event["before_ref"]==prior_ref,"Public chain identity mismatch")
        raw=public_response(public,event)
        replay_row=replay.get(ref)
        if replay_row:
            verify(replay_row["response_blob"]==event["response_blob"] and replay_row["frame_count"]==len(raw["frame"]),
                   "Reversible delta uses a different original source")
        previous=geometry(state,public,event,prior,raw,previous,replay_row)
        command=event["command_ref"]
        if event["action"]["id"]:
            dec,pred=read_public_decision_and_prediction(public,command+".json")
            check=read(public/"checks"/(command+".json"))
            verify(check["event_ref"]==ref and dec["before_ref"]==prior_ref and dec["action"]==event["action"],
                   "Policy evidence belongs to another command")
            original_decision(public,state,event,prior,raw,seq,dec,check,pred,report)
            inspect_residuals(public,state,event,dec,check,pred)
            contexts.consume(event,dec,check,prior,raw,state)
            fairness.consume(event,dec,check,state,projected_continuations.get(ref, ()))
            domains.consume(event,prior,dec,check,state)
        else:
            contexts.previous=None
        seq[ref]=event["sequence"]
        prior,prior_ref=raw,ref
    domains.finish(state)
    for receipt in report["obligation_ledger"]:
        for proof in receipt["verified_ports"]:
            if proof["adopted"]:
                point = dict(event=receipt["event"],query=proof["ref"],version=proof["version"],port=proof["port"])
                state.record("P24","frozen_old_use",point)
                if proof["status"]=="refuted":
                    state.record("P24","original_counterexample",point)
    for withdrawal in report.get("P24_scope_withdrawals", ()):
        state.record("P24","scope_withdrawal",withdrawal)
    for change in report.get("P24_confirmed_revisions", ()):
        for dimension in ("revised_binding","changed_next","confirmed_next"):
            state.record("P24",dimension,change)
    operation_evidence(public,state,seq)
    from tests.bench.v14_policy_evidence import inspect_programs,inspect_plans,inspect_macros
    inspect_programs(public,seq,state)
    inspect_plans(public,seq,state,report.get("projected_refutations"))
    program_conditions={r["event"]:r["program_condition"]
                        for r in (report.get("cognitive_closure") or {}).get("verdicts",())
                        if "program_condition" in r}
    for r in (report.get("cognitive_closure") or {}).get("verdicts",()):
        for fit in r.get("recovered_program_conditions",()):
            verify(fit["root"]["event"] not in program_conditions,"Program revision was fitted twice for one receipt")
            program_conditions[fit["root"]["event"]]=fit
    inspect_macros(public,seq,state,program_conditions)
    build_evidence(public,state)
    from tests.bench.v14_numeric_process import observe as numeric_read
    numbers=numeric_read(public)
    from tests.bench.v14_policy_evidence import inspect_construction_triggers
    inspect_construction_triggers(public,seq,numbers["P25.constructed_definition"][1]["prospective_uses"],state)
    for subkey,(gate,dim) in {
        "P18.joint_support":("P18","proposed_parts"), "P20.numeric_domain":("P20","numeric_domain"),
        "P21.numeric_phase":("P21","numeric_phase"), "P25.constructed_definition":("P25","typed_reverse_binding")
    }.items():
        matched,record=numbers[subkey]
        if matched:
            state.record(gate,dim,record)
    for witness in numbers["P18.joint_support"][1]["joint_writes"]:
        if witness["source"] and all(r in seq and seq[r]<seq[witness["event"]] for r in witness["source"]):
            state.record("P18","consumed_parts",witness)
            state.record("P19","joint_role",witness)
    result=state.result(game,len(seq))
    passed,details=result["P24"]
    failures=p24_continuation_failures(report)
    result["P24"]=(passed and not failures,dict(details,failures=failures))
    result["P22"][1]["original_action_domains"] = domains.contexts
    for alias,keys in (("abstract_control",("P33","I14")),("public_program_revision",("P36",))):
        result[alias]=(all(result[k][0] for k in keys),{"requires":keys,"missing":{k:result[k][1]["missing"] for k in keys}})
    return result


def grade_recorded_operations(directory,originals):
    """Standalone diagnostics for a native replay, with every cutoff bound to an original receipt."""
    catalog=read(Path(__file__).resolve().parents[2]/"config/official-public25-sources.json")
    events={}
    original_sources={}
    captures=0
    cutoffs=set()
    for path in (directory/"learning/operations").glob("*.json"):
        cutoffs.add(read(path)["cutoff"])
        captures+=1
    for public in originals:
        source=read(public/"arc-source.json"); game=source["game_id"]; pin=catalog["games"][game]
        verify(source["environment"]=="official_offline_http" and source["catalog_sha256"]==catalog["catalog_sha256"] and
               source["game_source_sha256"]==pin["source_sha256"] and source["metadata_sha256"]==pin["metadata_sha256"],
               "Unrecognized original public operation source")
        for path in (public/"events").glob("*.json"):
            e=read(path); events[e["event_id"]]=e["sequence"]
            if e["event_id"] in cutoffs:
                original_sources[e["event_id"]]=public
                check_command_binding(public,e,game)
                verify(public_response(public,e)["game_id"]==game,"Operation cutoff belongs to another original game")
    verify(cutoffs and cutoffs<=events.keys(),"Operation receipts lack original public cutoffs")
    result=Evidence(); operation_evidence(directory,result,events,original_sources=original_sources)
    report={"sources":list(map(str,originals)),"captures":captures,"observed":dict(result.counts),"omitted":result.omitted}
    if result.count_updates:
        report["count_updates"]=dict(result.count_updates)
    if result.join_updates:
        report["join_updates"]=dict(result.join_updates)
    if result.query_costs is not None:
        report["query_costs"]=result.query_costs
    if result.guard_costs:
        report["guard_search"]=dict(result.guard_costs)
    if result.literal_batches:
        report["literal_batches"]=dict(result.literal_batches)
    return report


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description="Independently verify a native operation replay against its original SDK inputs")
    parser.add_argument("replay_dir",type=Path)
    parser.add_argument("original_public",type=Path,nargs="+")
    args=parser.parse_args()
    print(json.dumps(grade_recorded_operations(args.replay_dir,args.original_public),ensure_ascii=False))
