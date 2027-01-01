"""Read-only, build-specific evidence index for the 78 fixed V22 obligations."""
import argparse
import ast
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
PLAN = "097bad3ab6516f0cee4bb3cc8ab509a58c7ae09f"
START = "e98006040e62721e7677aeb30ef73ca9a4b6b129"
INDEX = ("docs/changelog/2026-12-26-V21跨游戏最小差异抽象与滚动视域/"
         "V22以CAP和GAP为核心的统一认知架构/06-七十八项能力的实现与验收索引.md")
PIN = "e145bf5d5d702f2a89fbe1034d4f9166bb7d6d98b664c3f2394b96672d3e9739"
OWNERS = {"CAP 构造": 11, "GAP 程序": 49, "专算": 11, "独立边界": 7}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def read_index(data):
    require(sha256(data).hexdigest() == PIN, "changed 06 acceptance contract")
    answers = []
    for row in data.decode().splitlines():
        if not re.match(r"^\| [0-9]", row):
            continue
        _, item, owner, group, link, obligation, _ = (cell.strip() for cell in row.split("|"))
        number, name = item.split(" ", 1)
        ref = re.fullmatch(r"\[.+\]\(https://github.com/zdx3578/TddESCat/blob/([a-f0-9]{40})/"
                           r"([a-zA-Z0-9_./-]+)#L(\d+)-L(\d+)\)", link)
        require(ref and ref[1] == START and len(obligation) and len(group), "invalid source link "+link)
        start, end = int(ref[3]), int(ref[4])
        require(number == f"{len(answers)+1:02d}" and 0 < start <= end, "missing or duplicated task")
        answers.append(dict(id=number, name=name, owner=owner, group=group, test=obligation,
                            baseline=dict(path=ref[2], first=start, last=end)))
    require(Counter(r["owner"] for r in answers) == OWNERS, "changed task ownership")
    return answers


REVIEW = "a88ca287f99686eeb706b6d2e4f76f5f82bcbdb6"
WORKPLAN = "4a1b97426f1ffaca892d6f79b23e92398aa08c7572f48dae3aa66be2ceedcf24"


def bind_workplan(items, raw):
    """Attach the pinned audit obligations. Static routes confer no runtime evidence."""
    require(sha256(raw).hexdigest() == WORKPLAN, "changed runtime audit contract")
    plan = json.loads(raw)
    tasks = plan.pop("tasks")
    groups = plan["milestones"]
    require(plan["source"] == REVIEW and plan["foundations"][0] == PLAN
            and list(tasks) == [row["id"] for row in items] and len(items) == 78
            and list(groups) == ["1", "2"], "wrong task inventory")
    assigned = set()
    for phase, size in ((1, 44), (2, 34)):
        slots = groups[str(phase)]
        require(len(slots) == 4 and sum(len(s["tasks"]) for s in slots) == size, "wrong milestone size")
        for slot in slots:
            for number in slot["tasks"]:
                row = items[number-1]
                entry = tasks[f"{number:02d}"]
                require(number not in assigned and entry["stage"] == phase and entry["group"] == slot["name"]
                        and entry["owner"] == row["owner"] and entry["name"] == row["name"] and entry["check"],
                        "duplicated or reassigned obligation")
                assigned.add(number)
                row["work"] = dict(milestone=phase, group=entry["group"], route_at_review=entry["route"],
                                   acceptance=entry["check"], categories=[])
    require(assigned == set(range(1, 79)), "unassigned capability")
    require([c["id"] for c in plan["categories"]] == [f"{i:02d}" for i in range(1, 21)], "missing category")
    for category in plan["categories"]:
        targets = category["tasks"]
        require(targets and len(set(targets)) == len(targets) and set(targets) <= assigned
                and category["check"], "unbound category")
        for number in targets:
            items[number-1]["work"]["categories"].append(category["id"])
    plan["contract"] = WORKPLAN
    return plan


def snapshot(build, paths):
    """Read precisely these blobs, including builds outside this checkout."""
    entries = git("ls-tree", "-r", "-z", build, "--", *sorted(set(paths)))
    refs = {}
    for item in entries.split(b"\0"):
        if item:
            meta, path = item.decode().split("\t")
            mode, kind, blob = meta.split()
            require(kind == "blob" and mode in ("100644", "100755"), "non-source input "+path)
            refs[path] = blob
    with subprocess.Popen(["git", "cat-file", "--batch"], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        result = {}
        for path, blob in refs.items():
            proc.stdin.write((blob+"\n").encode())
            proc.stdin.flush()
            oid, kind, size = proc.stdout.readline().split()
            require(oid.decode() == blob and kind == b"blob", "changed source object")
            data = proc.stdout.read(int(size))
            require(proc.stdout.read(1) == b"\n" and len(data) == int(size), "incomplete source")
            result[path] = data
    require(proc.returncode == 0, "cannot read build sources")
    return result


def inventory(data, build):
    items = read_index(data)
    paths = [r["baseline"]["path"] for r in items]
    base = snapshot(START, paths)
    current = snapshot(build, paths)
    for r in items:
        ref = r["baseline"]
        path = ref["path"]
        original = base[path].splitlines(keepends=True)
        require(ref["last"] <= len(original), "invalid baseline location")
        fragment = b"".join(original[ref["first"]-1:ref["last"]])
        ref["sha256"] = sha256(fragment).hexdigest()
        active = current.get(path, b"")
        pos = active.find(fragment)
        same = pos >= 0 and active.count(fragment) == 1
        r["locator"] = dict(state="unique" if same else ("changed" if active else "absent"),
                            first=1+active.count(b"\n", 0, pos) if same else None,
                            file=sha256(active).hexdigest() if active else None)
    return items


# Links to a relevant *partial* test, not an assertion of the full contract.
SPECIALIST = {
    "julia-v22_window_focus": (67, 68,),
    "julia-v14_program_control": (67, 68,),
    "julia-v21_permutation_plans": (67, 68,),
    "julia-v22_rigid_ports": (10,),
    "julia-v21_response_composites": (10,),
    "julia-v21_rigid_supports": (10,),
    "julia-v22_role_pushout": (36,),
    "julia-v22_spatial_readings": (11,),
    "julia-v19_numeric_relevance": (11,),
    "julia-v21_phase_occupation": (11,),
    "julia-v21_spatial_crossing": (11,),
    "julia-v22_order_retrieval": (33,),
    "julia-v21_order_invalidation": (33,),
    "julia-v21_read_generation": (71, 72, 73, 74), "test_v21_read_generation": (71, 72, 73, 74),
    "julia-v21_order_domains": (33,),
    "julia-v21_order_context": (33, 35), "julia-v21_order_programs": (33,),
    "julia-v21_origin_derivations": (43, 60), "relation-receipts": (33, 36, 37, 38),
    "compute": (52,),
    "julia-v13_exact": (44, 47, 50),
    "julia-stitch_rounds": (57,),
    "julia-v22_plan_replay": (48,),
    "julia-finite_policy": (48,),
    "julia-v21_planning_mechanisms": (48,),
    "julia-v21_planning_partitions": (48,),
    "julia-v21_response_clocks": (8,),
    "julia-v21_stroke_clocks": (8,),
    "julia-v21_role_interfaces": (36,),
    "julia-v18_partition_rewrite": (38,),
    "julia-v22_self_forecast": (65,),
    "forecast-receipts": (65,),
    "julia-v22_rewrite_effects": (38,),
    "julia-v22_incremental_effects": (58,),
    "reuse-receipts": (38, 58),
    "julia-v19_numeric_partitions": (49, 58, 59),
    "julia-v21_role_vectors": (40,),
    "julia-v21_role_functions": (41,),
    "julia-v22_position_recovery": (41,),
    "julia-v21_goal_probability": (54,),
    "julia-v14_active_control": (51,),
    "special-receipts": (50, 51, 54),
    "julia-v22_literal_batch": (50, 51),
    "julia-v22_special_effects": (50, 51, 52),
    "julia-v22_response_calibration": (52, 54),
    "transport": (1, 3, 6, 14, 25),
    "v22_authority_trial": (2, 3, 4, 6, 14, 25, 76),
    "julia-v21_scoped_claims": (4, 42, 69),
    "julia-v21_recovery_protocol": (3, 6),
    "julia-v21_membership_learning": (3, 6, 9, 20),
    "julia-v21_member_checkpoint": (3, 6, 9, 58),
    "julia-v21_placement_effects": (11, 14, 15),
    "julia-v21_native_goal_fibers": (28, 39),
    "julia-v21_capability_selection": (43, 70),
    "julia-v21_native_projection": (43, 59, 69, 75),
    "julia-v21_service_projection": (32, 69),
    "julia-v21_dispatch_inventory": (2, 64),
    "julia-v21_slot_routes": (22, 59),
    "julia-v21_control_service": (4, 27, 32),
    "julia-v21_source_routes": (31, 32, 63, 78),
    "julia-v21_native_control": (18, 26, 28),
    "julia-v21_recursive_quotient": (17, 23, 29, 59),
    "julia-v22_quotient_paths": (17, 23, 59),
    "v22_quotient_paths": (17, 23, 59),
    "julia-v21_repeated_coverage": (25, 27),
    "julia-v21_process_conditions": (27, 55),
    "process-receipts": (25, 27, 55),
    "julia-v21_operator_monitor": (64, 66, 67),
    "julia-v19_execution_trace": (64,),
    "julia-v22_transfer": (34, 62),
    "julia-v22_transfer_runtime": (34, 62, 63),
    "julia-v22_grounding": (43, 61),
    "julia-v22_concepts": (45,),
    "julia-v22_gain_selection": (17, 53, 59, 71),
    "julia-v22_checkpoint_edges": (6, 58),
    "julia-v22_checkpoint_chunks": (6, 58, 59),
    "julia-v22_revision_conditions": (23, 58, 59),
    "julia-v22_reader_runtime": (9, 12, 14, 17, 19, 25, 28, 71),
    "julia-v22_information_orders": (31, 32, 53, 55),
    "julia-v22_information_routes": (31, 32, 53, 55),
    "julia-v22_role_review": (12, 13, 15, 17, 35),
    "julia-v22_role_service": (3, 13, 15, 27, 42),
    "julia-v22_history_paths": (55, 58, 59),
    "julia-v22_history_feedback": (8, 30, 55),
    "julia-v22_initial_prediction": (4, 23, 59),
    "julia-intervention_learning": (7, 9, 10, 13),
    "julia-relation_use": (5, 15, 16, 69),
    "julia-competitive_role_binding": (13, 15, 24),
    "julia-role_boundary_contrasts": (12, 18, 19),
    "julia-v22_grounded": (4, 24, 42, 58, 69),
    "julia-v22_kernel": (7, 43, 59, 75),
    "julia-v22_comparison": (26, 32, 53),
    "julia-v22_live_round": (31, 32),
    "julia-v22_operational_round": (31, 32),
    "julia-v22_response_admission": (12, 14, 18, 25),
    "julia-v22_phase_branches": (12, 18, 25),
    "v22_phase_branches": (12, 18, 25),
    "julia-v22_response_incidence": (9, 12, 20),
    "julia-v22_response_sources": (4, 18, 42),
    "julia-v22_role_contrasts": (12, 18, 26),
    "julia-v22_joint_preimage": (14, 22, 25, 28, 39),
    "julia-v22_projection_review": (15, 32, 66),
    "julia-v22_policy": (28, 29, 31, 32, 39),
    "julia-v22_guard_offsets": (47,),
    "julia-v22_lineage": (60, 65, 70, 73, 74),
    "julia-v22_joint_search": (17, 46),
    "julia-v22_join_support": (44,),
    "julia-v22_producer_nodes": (64,),
    "julia-v22_anti_unify": (56,),
    "julia-v21_process_terms": (56,),
    "julia-v22_unclaimed": (16,),
    "julia-v21_unclaimed": (16,),
    "julia-v21_role_rebinding": (34,),
    "observation-receipts": (16, 34),
    "julia-v22_window_routing": (67, 68),
    "julia-v14_window_diagnosis": (67, 68),
    "julia-v22_support_image_inputs": (59,),
    "julia-v22_open_diagrams": (37,),
    "julia-v21_open_programs": (37,),
    "julia-v22_integer_expressions": (49,),
    "julia-v22_payments": (24, 27, 29, 31, 32, 42),
    "julia-v22_relation_numeric_inputs": (11, 12, 33),
    "julia-v22_confirmation": (3, 4, 24, 27, 29, 42),
    "julia-v22_round_service": (30, 31, 32),
    "julia-v22_service_agenda": (30, 31, 32),
    "julia-v22_ties": (31, 32),
    "julia-v22_front": (31, 32),
    "julia-v22_commitment": (2, 4, 15, 21, 23, 32),
    "v22_commitment_audit": (2, 4, 15, 21, 23, 32, 63, 76),
    "v22_derived": (12, 56, 59, 71),
    "v22_partition_audit": (17, 19, 46, 58, 59),
    "v22_reader_audit": (12, 17, 71),
    "v22_response_audit": (9, 18, 20),
    "v22_role_audit": (9, 12, 18),
    "v22_round_audit": (31, 32),
    "v22_scope_audit": (12, 17, 19),
}

# Static links remain source locators. They convey no runtime evidence.
BRIDGES = (
    ((67, 68,), "Decision", "ACWindowReview", "WindowRouting", 'input,"window_review"'),
    ((67, 68,), "Decision", "ACConstructionSlice", "WindowRouting", 'input,"construction_slice"'),
    ((10,), "FiniteActions", "VisibleDiagram", "ResponseComposites", 'AdjacentEffects.registered_section(left,right,diagram)'),
    ((36,), "FiniteActions", "ACRolePushout", "RolePushout", 'buf,"role_pushout"'),
    ((11,), "Discovery", "ACMeasureIntervals", "PhaseOccupation", 'buf,"measure_intervals"'),
    ((11,), "Discovery", "ACOccupiedGap", "SpatialCrossing", 'buf,"occupied_gap"'),
    ((11,), "Discovery", "ACNumericRoles", "NumericRelevance", 'buf,"numeric_roles"'),
    ((33,), "Discovery", "ACOrderBounds", "OrderRetrieval", 'buf,"order_bounds"'),
    ((33,), "Discovery", "ACOrderCovers", "OrderRetrieval", 'buf,"order_covers"'),
    ((56,), "Programs", "ACAntiUnify", "ConceptTerms", 'buf,"anti_unify"'),
    ((16,), "Discovery", "ACUnclaimed", "UnclaimedObservations", 'input,"unclaimed"'),
    ((16,), "Discovery", "ACObservationAgenda", "UnclaimedObservations", 'input,"observation_agenda"'),
    ((67, 68), "Decision", "ACWindowOrder", "WindowRouting", 'input,"window_order"'),
    ((67, 68), "Decision", "ACWindowDemand", "WindowRouting", 'input,"window_demand"'),
    ((64,), "Programs", "ACProducerNodes", "ReuseAnalysis", 'buf,"producer_nodes"'),
    ((37,), "FiniteActions", "ACWireSchedule", "OpenRelationPrograms", 'input,"wire_schedule"'),
    ((65, 70, 73), "Transactions", "ACLineagePermission", "GeneratorLineage", "authority_request(31,"),
    ((17, 46), "Discovery", "ACJointSearch", "JointRefinements", 'input,"joint_search"'),
    ((36, 44), "FiniteActions", "ACJointBindings", "RelationSemantics", 'input,"join_support"'),
    ((44,), "FiniteActions", "ACJoinSupport", "RelationExecution", 'input,"join_support"'),
    ((49,), "Programs", "ACIntegerExpressions", "Measurement", 'input,"integer_expressions",BigInt'),
    ((43, 61), "Transactions", "ACGroundPrograms", "ComputeCapabilities", "authority_request(29,"),
    ((61,), "Transactions", "ACOriginRoute", "OriginDerivations", "authority_request(30,"),
    ((45,), "Discovery", "ACConcepts", "ConceptAlgebra", 'input,"concepts"'),
    ((45,), "Discovery", "ACRationalRank", "FactorRankAdapter", 'input,"rational_rank",BigInt'),
    ((62,), "Transfer", "ACTransferSequence", "V22TransferSequences", "reply=ask(8,rows;"),
    ((28, 39), "Transactions", "ACProducerDomain", "GoalWriteSupport", "authority_request(28,"),
    ((31, 32), "Transactions", "ACExperimentEntry", "PermutationRoutes", "authority_request(27,"),
    ((28, 29, 39), "Transactions", "ACFinitePolicy", "Plan", "authority_request(26,"),
    ((60, 70, 73), "Programs", "ACRevisionPair", "GeneratorPublication", 'input,"revision_roots"'),
    ((70, 73, 74), "Programs", "ACRevisionTrial", "GeneratorLineage", 'input,"revision_trial"'),
    ((24, 27, 42), "Transactions", "ACSourceVerdict", "ActionConfirmation", "authority_request(24,"),
    ((29, 31, 32), "Transactions", "ACMotionPayment", "MotionSettlements", "authority_request(25,"),
    ((18, 26, 32), "Decision", "ACRoleWitnesses", "RoleProposals", 'raw,"role_witnesses"'),
    ((4, 29, 31), "Transactions", "ACGoalPermission", "GoalSettlements", "authority_request(21,"),
    ((29, 31, 32), "Transactions", "ACGoalOffer", "ControlComponents", "authority_request(22,"),
    ((29, 31, 32), "Transactions", "ACGoalOutcome", "ControlComponents", "authority_request(23,"),
    ((3, 24, 27, 29), "Transactions", "ACRepeatQuestion", "ActionConfirmation", "authority_request(17,"),
    ((4, 24, 27, 29, 42), "Transactions", "ACRepeatAuthorization", "ActionConfirmation", "authority_request(18,"),
    ((3, 6, 24, 29), "Transactions", "ACRepeatRecovery", "ActionConfirmation", "authority_request(19,"),
    ((4, 29, 31, 42, 69), "Transactions", "ACControlPreflight", "ControlQualifications", "authority_request(20,"),
    ((15, 32, 66), "Decision", "ACProjectionReview", "RoleProposals", 'input,"projection_review"'),
    ((3, 4, 24, 27, 29, 42), "Transactions", "ACSeriesProof", "EffectConfirmation", "authority_request(15,"),
    ((3, 4, 24, 27, 29, 42), "Transactions", "ACStudyStep", "EffectConfirmation", "authority_request(16,"),
    ((2, 3, 6, 14, 25), "Transactions", "ACTransaction", "ActionAuthority", 'exchange(w,request,"authority")'),
    ((4, 42), "Transactions", "ACRightChange", "ActionAuthority", "authority_request(3,"),
    ((4, 31), "Transactions", "ACScreenGrants", "ActionAuthority", "answer=authority_request(9,"),
    ((4, 42, 58, 69), "Transactions", "ACGroundedConsumers", "KnowledgeDependencies", "authority_request(10,"),
    ((4, 24, 42), "Transactions", "ACProofVerdict", "KnowledgeDependencies", "authority_request(11,"),
    ((4, 6, 42, 58, 69), "Transactions", "ACRegistration", "KnowledgeDependencies", "authority_request(12,"),
    ((3, 4, 6, 27, 42), "Transactions", "ACControlEvidence", "ControlQualifications", "authority_request(13,"),
    ((3, 4, 27, 42, 69), "Transactions", "ACScopedFacts", "ScopedClaims", "authority_request(14,"),
    ((4, 23, 32), "Transactions", "ACRemainingSuppliers", "OperationalCommitment", "authority_request(7,"),
    ((18, 23), "Transactions", "ACObservedGroups", "OperationalCommitment", "authority_request(8,"),
    ((21, 23), "Decision", "ACObligations", "OperationalCommitment", 'request,"obligations"'),
    ((7,), "FiniteActions", "ActionMatch", "NativeActionCategory", 'request,"matches"'),
    ((28, 39), "FiniteActions", "JointGoalFiber", "NativeGoals", 'fields=action_exchange(worker,request,"preimage"'),
    ((14, 22, 25, 28, 39), "FiniteActions", "ACJointGoalStatus", "RoleProposals", 'proof=goal_fiber(active,answers;'),
    ((59, 69), "FiniteActions", "ActionProjection", "NativeProjection", 'request,"projection"'),
    ((9, 20), "Discovery", "ACIncidence", "ResponseIncidence", 'request,"incidence"'),
    ((12,), "Discovery", "ACOffsets", "RoleBindings", 'request,"offsets"'),
    ((14, 22), "Discovery", "ACRebind", "RoleBindings", '"restrict" : "rebind"'),
    ((17,), "Discovery", "ACQuotientFrontier", "RecursiveQuotients", 'request,"partitions"'),
    ((17,), "Discovery", "ACMinima", "PartitionSearch", 'request,"minima"'),
    ((17, 53, 59, 71), "MethodGeneration", "ACGainSelect", "PartitionSearch", 'request,"gain_select"'),
    ((34, 62), "Transfer", "ACTransferRoles", "V22Transfer", 'request,"transfer"'),
    ((26, 53), "Decision", "ACComparison", "NativeAgenda", 'input,"comparison"'),
    ((30,), "Decision", "ACDeadline", "NativeAgenda", 'input,"deadline"'),
    ((31,), "Decision", "ACServiceFront", "NativeAgenda", 'input,"service_front"'),
    ((32,), "Decision", "ACRound", "NativeAgenda", 'input,"round"'),
    ((12, 14, 25), "Discovery", "ACInverseOffsets", "RoleBindings", 'request,"inverse"'),
    ((12, 17, 19, 71), "Programs", "ACFitRole", "OperationalRoles", 'fields=action_exchange(worker,request,"fit_role"'),
    ((12, 14, 17, 19, 25), "Programs", "ACBoundRole", "OperationalRoles", 'return action_exchange(worker,request,"fit_role"'),
    ((12, 21), "Programs", "ACInterpret", "RoleReaders", 'request,"interpret"'),
    ((25, 31), "Decision", "ACPublicDomain", "MechanismPrediction", 'input,"public_domain"'),
    ((26, 31, 32), "Decision", "ACAdjacentDecision", "QuotientControl", 'reply=action_exchange(worker,request,"public_domain")'),
    ((25, 31), "Decision", "ACOfferOrder", "RoleProposals", 'raw,"trial_order"'),
    ((31, 32), "Decision", "ACLeadCommands", "NativeAgenda", 'input,"leaders"'),
    ((29, 32), "Decision", "ACServicePlan", "NativeAgenda", 'input,"service_plan"'),
    ((31, 32), "Decision", "ACServiceOrder", "NativeAgenda", 'input,"service_order"'),
    ((5, 30, 32), "Decision", "ACDuties", "NativeAgenda", 'input,"duties"'),
    ((25, 27), "Decision", "ACObservedRestriction", "ProcessConditions", 'raw=action_exchange(worker,request,"public_domain")'),
    ((25, 31, 32), "Decision", "ACRankedAlternatives", "AdjacentIntake", 'raw=NativeActionCategory.exchange(worker,request,"public_domain")'),
    ((26, 32), "Decision", "ACPreservation", "NativeTies", 'input,"preserve"'),
    ((25, 31, 32), "Decision", "ACTiedProbes", "NativeTies", 'input,"tied_probes"'),
    ((31, 32, 53, 55), "Decision", "ACInformationOrders", "InformationRoutes", 'input,"information_orders"'),
    ((13, 15, 35), "Decision", "ACRoleReview", "RoleBindingExperiments", 'println(input,"1 ",sum(t->length(t.possible),trials))'),
    ((12, 17), "Decision", "ACRoleReadout", "RoleBindingExperiments", 'println(input,"2 ",n)'),
    ((55, 58, 59), "Programs", "ACHistoryPaths", "CircuitLearning", 'input,"history_paths"'),
    ((8, 30, 55), "Decision", "ACHistoryFeedback", "CircuitLearning", 'input,"history_feedback"'),
    ((34, 62), "Transfer", "ACTransferAdmission", "V22TransferRuntime", 'reply=ask(5,'),
    ((34, 62), "Transfer", "ACTransferExplore", "V22TransferRuntime", 'reply=ask(6,'),
    ((34, 62), "Transfer", "ACTransferResolve", "V22TransferRuntime", 'verdict=ask(7,'),
)


def source_bridges(items, build):
    pairs = [(ids, f"gap/ActionCognition/gap/{module}.gi", producer,
              f"julia/TddESCat/src/{consumer}.jl", call)
             for ids, module, producer, consumer, call in BRIDGES]
    sources = snapshot(build, [path for _, p, _, c, _ in pairs for path in (p, c)])
    for ids, p, producer, c, call in pairs:
        definition = re.compile(r"(?:^"+producer+r"\s*:= function|InstallGlobalFunction\("+producer+r",)")
        made = [i for i, line in enumerate(sources.get(p, b"").decode().splitlines(), 1) if definition.search(line)]
        read = [i for i, line in enumerate(sources.get(c, b"").decode().splitlines(), 1)
                if call in line and not line.lstrip().startswith("#")]
        if len(made) == len(read) == 1:
            for number in ids:
                items[number-1]["bridges"].append(dict(name=producer, producer=p+"#L"+str(made[0]),
                                                        consumer=c+"#L"+str(read[0])))


def evidence_file(root, relative, digest=None):
    path = root/relative
    require(path.is_file() and path.resolve().is_relative_to(root), "invalid evidence file "+str(path))
    raw = path.read_bytes()
    address = sha256(raw).hexdigest()
    require(digest is None or digest == address, "changed evidence file "+str(path))
    return address, raw


CHECKER_DIRS = {"benchmarks": "tests/bench", "scripts": "scripts", "observers": "python/src/tddesc_tools",
                "configuration": "config"}


def checker_inventory(commit):
    """Discover the exact versioned checker inputs from committed blobs without importing that build."""
    raw = git("show", commit+":scripts/v21_capture_identity.py")
    if b"\nVERIFIER_SCOPE = 2\n" not in raw:
        return None
    paths = git("ls-tree", "-r", "-z", "--name-only", commit, "--", *CHECKER_DIRS.values())
    return checker_names(paths.decode().split("\0"))


def checker_names(paths):
    """Use the committed inventory for both the individual attempt and the sealed batch."""
    files = set()
    for path in paths:
        if re.fullmatch(r"(?:(?:scripts|tests/bench)/[^/]+\.(?:py|jl)|python/src/tddesc_tools/[^/]+\.py"
                        r"|config/v2[12][^/]*\.(?:toml|json))", path):
            files.add(path)
    require({"scripts/v21_capture_identity.py", "scripts/v22_role_health.py", "config/v22_health_metrics.json",
             "python/src/tddesc_tools/window_observer.py", "tests/bench/v22_phase_consumption.py"} <= files,
            "Incomplete verifier sources")
    return files


def verifier_files(verifier):
    files = checker_inventory(verifier["commit"])
    names = {folder+"/"+key: value for label, folder in CHECKER_DIRS.items()
             for key, value in verifier.get(label, {}).items()}
    if files is not None:
        require(verifier.get("scope_version") == 2 and names.keys() == files
                and all(type(v) is str and re.fullmatch("[0-9a-f]{64}", v) for v in names.values()),
                "Missing or invalid verifier inputs")
    else:
        require("scope_version" not in verifier, "Unsupported verifier version")
    return names


def stage(root):
    root = root.resolve(strict=True)
    status_digest, contents = evidence_file(root, "status.json")
    status = json.loads(contents)
    require(status.get("schema") == 22 and status.get("complete") is True
            and status["started_ns"] < status["ended_ns"], "unfinished evidence "+str(root))
    manifest_digest, contents = evidence_file(root, "manifest.json", status["manifest"])
    identity = json.loads(contents)
    verifier = identity["verifier"]
    commit = verifier["commit"]
    require(re.fullmatch("[0-9a-f]{40}", commit) and verifier["dirty"] is False
            and identity["source_tree"] == git("rev-parse", commit+"^{tree}").decode().strip()
            and identity["stage"] == status["stage"], "different source or incomplete identity")
    named = verifier_files(verifier)
    if status["stage"] == "regression":
        for suite in status["summary"]["julia"]:
            require(re.fullmatch("julia-[A-Za-z_0-9]+", suite), "unidentified suite")
            named["tests/julia/"+suite[6:]+".jl"] = None
    require(named and all(re.fullmatch("[A-Za-z_0-9/.-]+", f) and ".." not in f for f in named),
            "missing or invalid checker sources")
    files = snapshot(commit, named)
    require(files.keys() == named.keys() and all(not d or sha256(files[p]).hexdigest() == d
            for p, d in named.items()), "verifier differs from recorded build")
    fields = ("profile", "suite", "games", "agent")
    scope = digest([identity[k] for k in fields]) if all(k in identity for k in fields) else None
    return dict(stage=status["stage"], build=commit, root=str(root), manifest=manifest_digest,
                status=status_digest, scope=scope), status



def add_evidence(report, evidence, tasks, facets, **details):
    entry = dict(source=evidence, facets=list(facets), **details)
    report["evidence"].append(entry)
    index = len(report["evidence"]) - 1
    current = details.get("public", {}).get("build", report["stages"][evidence]["build"]) == report["build"]
    for task in tasks:
        row = report["items"][task-1]
        row["evidence"].append(index)
        if current:
            for facet in facets:
                row["observed"][facet] += 1


PYTHON_PROBES = {
    "test_v22_health.": (76,), "test_v22_live_health.": (76,), "test_v22_health_catalog.": (76,),
    "test_v21_review_delivery.": (77,), "test_v21_review_cadence.": (77,), "test_v22_reflection.": (77,),
    "test_v21_operator_monitor.": (66, 67, 68),
    "test_v22_producer_nodes.": (64,), "test_v22_native_traffic.": (64, 75),
    "test_v22_object_history.": (20, 23, 76), "test_v22_receipts.": (76,),
    "test_v22_motion_votes.": (76,), "test_v22_policy_question.": (76,),
    "test_v22_circuit_audit.": (52, 76), "test_v22_notebook.": (75,),
    "test_v22_transfer_sequences.": (62, 63),
    "test_v19_action_category.": (25, 75, 76), "test_v22_read_applications.": (71, 72, 73, 74),
    "test_v22_relation_review.": (33, 36, 37, 59, 64, 76),
    "test_v22_construct_effects.": (43, 44, 45, 46),
    "test_v22_numeric_effects.": (47, 48, 49),
    "test_v22_special_effects.": (50, 51, 52, 54),
    "test_v22_response_calibration.": (52, 54),
    "test_v22_transfer_effects.": (34, 62, 63),
    "test_v22_growth_effects.": (53, 56, 57, 70),
    "test_v22_self_effects.": (65,),
    "test_v22_settled_effects.": (2, 5, 7, 23, 75, 77),
    "test_v22_evidence_effects.": (2, 3, 5, 6, 75),
    "test_v22_case_review.": (75,),
    "test_v22_transfer_scope.": (9, 12, 17, 19, 20, 27, 35),
    "test_v22_transfer_plan.": (9, 12, 17, 19, 20, 27, 35),
    "test_v22_partial_roles.": (9, 12, 17, 19, 20, 27, 35),
    "test_v22_review_consumers.": (75, 77),
    "test_v22_finite_capabilities.": (43, 76), "test_v22_paid_chain.": (63, 76),
    "test_v22_lifecycle.": (75, 76, 77), "test_v22_generated_routes.": (26, 29),
    "test_v22_paid_revisions.": (73, 74, 76),
    "test_v22_guarded_preparations.": (28, 29), "test_v22_generated_successors.": (27, 29, 78),
    "test_v22_generated_delay.": (27, 78), "test_v22_method_chains.": (72, 73, 74),
    "test_v22_revision_binding.": (71, 72, 73),
    "test_v22_generated_utility.": (26, 29, 78),
    "test_v22_collection_io.": (75,),
    "test_v22_reading_effects.": (8, 11, 12, 16, 17, 19),
    "test_v22_goal_effects.": (26, 27, 28, 39, 78),
    "test_v22_proof_effects.ScopedProofs.": (4, 42),
    "test_v22_proof_effects.Sources.": (60,),
    "test_v22_repair_review.": (20, 35, 61),
    "test_v22_proof_effects.Grounding.": (61,),
    "test_v22_feedback_effects.": (30, 67, 68, 69, 77),
    "test_v22_foundation.": (7, 9, 23),
    "test_v22_guard_images.": (49, 58, 59),
    "test_v22_role_health.": (40, 41), "test_v22_guard_recovery.": (40,),
    "test_v21_order_replay.": (33,), "test_v21_origin_derivations.": (43, 60),
    "test_v22_origin_routes.": (60, 63), "test_v22_fibre_synthesis.": (71, 72),
    "test_v22_process_health.": (27, 55), "test_v22_phase_consumption.": (23, 76),
}


def python_successes(stream, commit, names):
    """Match unittest's two verbose layouts against the pinned test methods."""
    successes = Counter()
    current = description = None
    documentation = {}
    for line in stream.decode().splitlines():
        match = re.fullmatch(r"(test_\w+) \(([\w.]+)\)(?: \.\.\. (.*))?", line)
        if match:
            label, name, line = match.groups()
            current = name if name in names and name.endswith("."+label) else None
            description = None
            if line is None and current:
                module, cls, method = current.rsplit(".", 2)
                if module not in documentation:
                    path = "tests/python/"+module.replace(".", "/")+".py"
                    source = snapshot(commit, [path]).get(path)
                    require(source, "Missing source for verbose test description")
                    documentation[module] = {
                        (c.name, f.name): doc.splitlines()[0].strip()
                        for c in ast.parse(source).body if isinstance(c, ast.ClassDef)
                        for f in c.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
                        if (doc := ast.get_docstring(f, clean=False)) and doc.strip()}
                description = documentation[module].get((cls, method))
                if not description:
                    current = None
                continue
            if current is None:
                continue
        elif description is not None:
            prefix = description+" ... "
            description = None
            if not line.startswith(prefix):
                current = None
                continue
            line = line[len(prefix):]
        # A notebook case may print progress before its final standalone ok.
        if current and line == "ok":
            successes[current] += 1
            current = None
        elif line.startswith(("skipped ", "ERROR", "FAIL")):
            current = None
    return successes


def python_probes(root, status, record):
    totals = status["summary"].get("python")
    if totals is None:
        return
    # Read the command as data from the sealed build, never import a
    # verifier from another snapshot or execute a recorded command.
    commit = json.loads(evidence_file(root, "manifest.json")[1])["verifier"]["commit"]
    source = snapshot(commit, ["scripts/v22_regression.py"])["scripts/v22_regression.py"]
    strings = {stmt.targets[0].id: stmt.value.value for stmt in ast.parse(source).body
               if isinstance(stmt, ast.Assign) and isinstance(stmt.targets[0], ast.Name)
               and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str)}
    required, = (ast.literal_eval(stmt.value) for stmt in ast.parse(strings["PYTHON"]).body
                 if isinstance(stmt, ast.Assign) and isinstance(stmt.targets[0], ast.Name)
                 and stmt.targets[0].id == "required")
    require(set(required) == totals["required"].keys(), "Incomplete named Python test groups")
    address, raw = evidence_file(root, "unittest.command.json")
    item = json.loads(raw)
    command = item["command"]
    require(status["started_ns"] <= item["start_ns"] < item["end_ns"] <= status["ended_ns"]
            and item["code"] == 0 and item["log"] == "unittest.log" and
            command[1:4] == ["-B", "-c", strings["IMPORTS"]+strings["PYTHON"]] and len(command) == 5
            and Path(command[-1]).name == "tests.json", "Different Python test discovery")
    log, stream = evidence_file(root, "unittest.log", item["log_sha256"])
    summary, data = evidence_file(root, "tests.json")
    inventory = json.loads(data)
    names, skipped = inventory["tests"], inventory["skipped"]
    require(len(names) == len(set(names)) == totals["discovered"] and len(skipped) == totals["skipped"]
            and set(skipped) <= set(names) and inventory["required"] == totals["required"]
            and re.search(rb"^Ran "+str(len(names)).encode()+rb" tests in [0-9.]+s$", stream, re.M)
            and stream.rstrip().splitlines()[-1] ==
            (f"OK (skipped={len(skipped)})" if skipped else "OK").encode(), "Changed Python test inventory")
    successes = python_successes(stream, commit, set(names))
    for group, tasks in PYTHON_PROBES.items():
        if group not in totals["required"]:
            continue
        ids = [test for test in names if test.startswith(group)]
        require(ids and ids == totals["required"][group] and not set(ids).intersection(skipped)
                and all(successes[name] == 1 for name in ids), "Missing or repeated Python cases in "+group)
        record(tasks, ["specialist"], command="unittest", seal=address, log=log, inventory=summary, checked=ids)


PAIRED_RECEIPTS = {
    "directed-receipts": (("test_v22_directed_receipts.Directed",), {"directed-orders.json"},
                          {"test_v22_directed_receipts.Directed.test_receipts"}),
    "placement-receipts": (("test_v22_native_placements.NativePlacements",), {"placement-orders.json"},
                           {"test_v22_native_placements.NativePlacements.test_julia_issues_rebuilt_before_reading_the_receipt"}),
    "revision-receipts": (("test_v22_revision_trials.NativeRevisions",), {"revision-orders.json"},
                          {"test_v22_revision_trials.NativeRevisions.test_receipts"}),
    "whole-receipts": (("test_v22_whole_trials.NativeWholes",), {"whole-orders.json"},
                       {"test_v22_whole_trials.NativeWholes.test_receipts"}),
    "lift-receipts": (("test_v21_lift_conflicts",), {"joint-lift.json"},
                      {"test_v21_lift_conflicts.JointLiftTests.test_all_pairs_overlap_but_the_full_group_is_distinguished",
                       "test_v21_lift_conflicts.JointLiftTests.test_live_julia_handoff"}),
    "forecast-receipts": (("test_v22_native_effects.ForecastReceipts",),
                          {"self-forecast.json"},
                          {"test_v22_native_effects.ForecastReceipts.test_held_out_parent_errors"}),
    "reuse-receipts": (("test_v22_rewrite_effects", "test_v22_incremental_effects"),
                       {"rewrite.json", "partition-readers.json", "incremental.json"},
                       {"test_v22_rewrite_effects.RewriteEffects.test_native_readers",
                        "test_v22_rewrite_effects.RewriteEffects.test_native_replay",
                        "test_v22_incremental_effects.ContinuationTests.test_sealed_julia_stage_order_and_corruption"}),
    "special-receipts": (("test_v22_native_effects.SpecialReceipts",),
                         {"special.json", "design.json", "failure.json", "goal.json"},
                         {"test_v22_native_effects.SpecialReceipts.test_role_order_and_slots",
                          "test_v22_native_effects.SpecialReceipts.test_real_consumer_and_withdrawal",
                          "test_v22_native_effects.SpecialReceipts.test_risk_offer_without_issuance"}),
    "observation-receipts": (("test_v21_unclaimed", "test_v21_role_rebinding"),
                             {"observation-service.json", "translated-role.json"},
                             {"test_v21_unclaimed.FirstObservationTests.test_paid_audience_reconstructed_without_additional_votes",
                              "test_v21_role_rebinding.RoleRebindingTests.test_issued_julia_results"}),
    "process-receipts": (("test_v21_process_audit", "test_v21_repeated_coverage"),
                         {"process.json", "coverage.json"},
                         {"test_v21_process_audit.ProcessTests.test_native_signed_learning",
                          "test_v21_repeated_coverage.RepeatedCoverage.test_reconstruct_unanswered_alternative"}),
    "relation-receipts": (("test_v21_order_context", "test_v21_open_programs.HandoffMonitor",
                           "test_v21_open_programs.EffectDiagrams.test_protected_answers_and_deletions"),
                          {"context.json", "partition-readers.json"},
                          {"test_v21_order_context.ContextTest.test_counterexample_and_application",
                           "test_v21_open_programs.HandoffMonitor.test_coverage_windows_restart_and_exclude_unknown_answers",
                           "test_v21_open_programs.EffectDiagrams.test_protected_answers_and_deletions"}),
}


def paired_receipts(root, name, item, contents):
    """These are verbose unittest runs with Julia data, not JSON-producing benchmarks."""
    selectors, files, required = PAIRED_RECEIPTS[name]
    expected = ["-B", "-m", "unittest", "-v", *("tests.python."+entry for entry in selectors)]
    require(item["command"][1:] == expected, "different paired evidence command")
    text = contents.decode()
    ids = re.findall(r"^(test_\w+) \(tests\.python\.([\w.]+)\) \.\.\. ok$", text, re.M)
    lines = text.rstrip().splitlines()
    names = {test for _, test in ids}
    unit = "test" if len(names) == 1 else "tests"
    require(len(lines) >= 3 and lines[-1] == "OK" and len(names) == len(ids) and required <= names
            and re.fullmatch(rf"Ran {len(names)} {unit} in [\d.]+s", lines[-3])
            and all(full.endswith("."+part) and any(full == sel or full.startswith(sel+".") for sel in selectors)
                    for part, full in ids), "missing, duplicated or skipped paired evidence")
    paired = item.get("paired")
    # The first process-only build did not seal the input digests in the command.
    if paired is not None or name != "process-receipts" or (root/"relation-receipts.command.json").is_file():
        require(type(paired) is dict and paired.keys() == files, "missing paired receipt seals")
        for path, address in paired.items():
            require(evidence_file(root, path)[0] == address, "changed paired receipt "+path)
    return dict(checked=sorted(names), paired=paired)


def checked_read_generation(root, item, answer):
    from tests.bench.test_v21_read_generation import opportunity_cycles, verify_cycles

    sources = ["read_legacy.json", "read_screening.json"]
    sealed = item.get("paired")
    require(isinstance(sealed, dict) and set(sealed) == set(sources)
            and [Path(k).name for k in item["command"][-2:]] == sources, "Missing read generation inputs")
    packets = []
    for name in sources:
        require(isinstance(sealed[name], str), "Unsealed read generation inputs")
        packets.append(json.loads(evidence_file(root, name, sealed[name])[1]))
    legacy = verify_cycles(packets[0], comparisons={})
    screened = opportunity_cycles(packets[1])
    require(legacy["counts"]["uses"] > 0 and len(legacy["grants"]) == 2
            and answer == dict(legacy, opportunity=screened), "Different read generation replay")
    return dict(paired=sealed, grants=screened["grants"], paid=screened["counts"]["uses"])


def regression(root, status, record):
    python_probes(root, status, record)
    for name, tasks in SPECIALIST.items():
        if not (root/(name+".command.json")).exists():
            require(name not in status["summary"].get("julia", {}) and
                    not (name == "compute" and name in status["summary"]), "missing reported suite")
            continue
        address, raw = evidence_file(root, name+".command.json")
        item = json.loads(raw)
        require(status["started_ns"] <= item["start_ns"] < item["end_ns"] <= status["ended_ns"]
                and item["code"] == 0 and item["log"] == name+".log", "unverified command "+name)
        log, contents = evidence_file(root, item["log"], item["log_sha256"])
        details = dict(command=name, seal=address, log=log)
        facets = ["specialist"]
        if name.startswith("julia-"):
            source = name[6:]+".jl"
            sections = re.findall(rb"\|\s*(\d+)\s+(\d+)\s+[\dm.]+s\s*$", contents, re.M)
            checks = sum(int(n) for n, _ in sections)
            require(any(Path(arg).name == source for arg in item["command"]) and
                    all(n == k for n, k in sections) and len(sections) == item["sections"] and
                    0 < checks == item["passed"] == status["summary"]["julia"][name],
                    "incomplete Julia check "+source)
            details["assertions"] = checks
        elif name in PAIRED_RECEIPTS:
            details.update(paired_receipts(root, name, item, contents))
        elif name == "compute":
            expected = ["-I", "-B", "-c",
                        'import sys,unittest;sys.path.insert(0,"python/compute/src");unittest.main(module=None)',
                        "discover", "-s", "python/compute/tests", "-p", "test_*.py", "-v"]
            lines = contents.decode().splitlines()
            tests = re.findall(r"^(test_\w+) \(([\w.]+)\) \.\.\. ok$", contents.decode(), re.M)
            ids = {test for _, test in tests}
            verified = {"test_learning.ComputeLearningTest.test_circuit_mask_and_resume",
                        "test_design_batch.ProspectiveBatch.test_every_draw_and_projection_with_rebinding",
                        "test_posterior.JointReceiptPosterior.test_parameter_update_reuses_the_same_weighted_log_likelihood"}
            require(item["command"][1:] == expected and len(ids) == len(tests) == status["summary"]["compute"]
                    and verified <= ids and all(test.endswith("."+case) for case, test in tests)
                    and lines[-1:] == ["OK"] and len(lines) >= 3
                    and re.fullmatch(rf"Ran {len(ids)} tests in [\d.]+s", lines[-3]),
                    "incomplete native compute tests")
            details.update(checked=sorted(verified), tests=len(ids))
        elif name == "transport":
            seal, raw = evidence_file(root, "transport/grade/assertions.jsonl")
            outcomes = [json.loads(line) for line in raw.splitlines()]
            require([r["id"] for r in outcomes] == [f"P{n:02d}" for n in range(1, 9)] and
                    all(r["status"] == "PASS" and r["evidence"] for r in outcomes), "missing transport check")
            details.update(result=seal, assertions=len(outcomes))
        else:
            require(item["result"] == name+".json" and any(Path(arg).name == name+".py"
                    for arg in item["command"]), "different independent checker")
            seal, raw = evidence_file(root, item["result"], item["sha256"])
            answer = json.loads(raw)
            require(answer and isinstance(answer, dict), "empty independent result")
            facets.append("independent")
            details["result"] = seal
            if name == "test_v21_read_generation":
                details.update(checked_read_generation(root, item, answer))
            elif name == "v22_authority_trial":
                audit = answer["audit"]
                require(audit["withdrawn"] > 0 and audit["quarantined"] > 0 and audit["recovered"] > 0
                        and audit["counterexamples"] > 0, "missing fault tests")
                details["cases"] = audit
                record((2, 4, 6), ["specialist_withdrawal"], **details)
            elif name == "v22_commitment_audit":
                require(answer["rejected"] and answer["invalid_replacements"], "unverified withdrawal")
                details["cases"] = {k: answer[k] for k in ("rejected", "invalid_replacements")}
                record((2, 4, 23), ["specialist_withdrawal"], **details)
        record(tasks, facets, **details)


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def interventions(root, kind, summary, record):
    import gzip

    key = "plan" if kind == "refine" else "schedule"
    schedule = json.loads(evidence_file(root, key+".json", summary[key])[1])
    seal, raw = evidence_file(root, "outcomes.json")
    outcomes = json.loads(raw)
    arms = outcomes["trials"]
    require(summary["confirmed"] == len(arms) == len(schedule["commands"]) == len(outcomes["answers"]) > 0
            and len({a["arm"] for a in arms}) == len(set(map(tuple, schedule["commands"]))) == len(arms), "missing or repeated SDK trial")
    prefix = None
    verified = 0
    replies = {}
    panel = None
    for arm, command in zip(arms, schedule["commands"], strict=True):
        path = arm["arm"]
        _, blob = evidence_file(root, path, arm["sha256"])
        rows = gzip.decompress(blob).splitlines()
        require(len(rows) == 2*(arm["verified"]+1), "truncated SDK comparison")
        events, source = [], []
        for step in range(len(rows)//2):
            request, reply = map(json.loads, rows[2*step:2*step+2])
            ticket = request["ticket"]
            require(ticket["step"] == step and ticket["arm"] == path and ticket["source"] == "PublicSDK"
                    and ticket["seal"] == summary[key] and reply["received_ns"] >= request["sent_ns"]
                    and reply["digest"] == digest(reply["reply"]), "unaligned SDK reply")
            events.append([ticket["game"], ticket["command"], reply["digest"]])
            if prefix is None and step < arm["verified"]:
                source.append(dict(action=ticket["command"], response=reply["reply"]))
        if prefix is None:
            require(source and digest(source) == schedule["prefix"], "different frozen SDK prefix")
            prefix = events[:-1]
            if kind == "derived":
                panel = dict(frame=source[-1]["response"]["frame"][-1], arms=[])
        require(arm["status"] == "aligned" and events[:-1] == prefix
                and events[-1][1:] == [command, arm["receipt"]]
                and events[-1][0] == prefix[0][0], "different intervention prefix or outcome")
        verified += arm["verified"]
        if kind == "refine" and "scope" in schedule:
            replies[tuple(command)] = reply["reply"]["frame"][-1]
        if panel is not None:
            panel["arms"].append(dict(command=command, frames=reply["reply"]["frame"]))
    extra = {}
    if kind == "refine":
        from scripts.v22_transfer_plan import verify as verify_scope
        manifest = json.loads(evidence_file(root, "manifest.json")[1])
        scope = verify_scope(root, manifest, schedule, outcomes.get("scope"), summary.get("scope"), replies)
        if scope is not None:
            extra["role_scope"] = digest(scope)
    require(verified == summary["verified_prefix"], "incorrect prefix denominator")
    tasks = {"readers": (9, 12, 14, 17, 27, 71), "derived": (9, 12, 14, 27, 56, 59, 71),
             "refine": (9, 12, 17, 19, 20, 27, 35)}[kind]
    record(tasks, ["intervention"], schedule=summary[key], outcomes=seal, prefix=schedule["prefix"],
           confirmed=len(arms), prefix_receipts=verified, game=prefix[0][0], **extra)
    return digest(panel) if panel is not None else None



def supplemental(root, kind, summary, record):
    def read(name):
        return json.loads(evidence_file(root, name+".json")[1])

    if kind == "methods":
        rows = summary["lineage"]
        withdrawals = read("withdrawals")
        require(len(rows) == len(withdrawals) == summary["committed_generations"] == summary["withdrawal_checks"] == 2
                and summary["control"] is False, "unbound computation lineage")
        prior = set()
        for i, stem in enumerate(("child", "grandchild")):
            row = rows[i]
            proposal = read(stem+"_review.proposal")
            verdict = read(stem+"_review.verdict")
            require(row["authority"] == "calculation_only" and row["accepted"] is True
                    and verdict == {k: v for k, v in row.items() if k not in ("consumed", "next_source")}
                    and read(stem+"_use.lineage") == rows[:i+1]
                    and row["proposal"] == digest(proposal) and proposal["proposed_ns"] < row["verified_ns"]
                    and proposal["closed"] == row["closed"] != row["review"]
                    and (not i or rows[i-1]["next_source"] == row["closed"])
                    and row["next_source"] not in prior | {row["review"], row["closed"]}
                    and row["review"] not in prior, "invalid generation or unconsumed method")
            prior.update((row["closed"], row["review"]))
            expected = {row["closed"]} | {r[k] for r in rows[i:] for k in ("generator", "consumed")}
            case = withdrawals[i]
            require(case["root"] == row["closed"] and set(case["retired"]) == expected and
                    not expected.intersection(case["retained"]) and
                    all(r[k] in case["retained"] for r in rows[:i] for k in ("generator", "consumed")),
                    "withdrawal crossed generation")
        record((64, 65, 71, 72, 73, 74), ["specialist"], family=summary["scope"], lineage=digest(rows),
               generations=len(rows))
        record((42, 73), ["specialist_withdrawal"], cases=digest(withdrawals), withdrawals=len(rows))
    elif kind == "constructions":
        first, second = read("run-1"), read("run-2")
        require(summary["authorized"] is False and summary["restarts"] == 1 and
                first["exhaustive"] == summary["exhaustive"] > 0 and
                first["compiler"]["generated"] == second["compiler"]["generated"] and
                all(first[k] == second[k] for k in ("local", "signed", "restored"))
                and summary["conflicts"] + summary["supported"] == summary["questions"],
                "unreproducible categorical constructions")
        record((22, 36, 43, 59, 67), ["specialist"], first=digest(first), restart=digest(second),
               conflicts=summary["conflicts"], examples=summary["exhaustive"])
    elif kind == "replay":
        for case, field, tasks in (("v22_role_equivalence", "services", (7, 12, 18, 32)),
                                   ("v22_domain_prefix", "prefix", (9, 14, 17, 25, 59))):
            if field not in summary:
                continue
            item = read(case+".command")
            require(item["code"] == 0 and item["result"] == case+".json", "missing replay")
            seal, raw = evidence_file(root, case+".json", item["sha256"])
            data = json.loads(raw)
            result = data if field == "services" else data["totals"]
            require(result == summary[field], "replay summary differs")
            record(tasks, ["replay"], command=case, result=seal, archive=summary["archive"])
    else:
        raise ValueError("no evidence reader for "+kind)


def handoff_index(report, game):
    """Bind both passes to the same individual questions before attributing fork gains."""
    require(report["game"] == game and report["causal_authority"] is False, "unbound handoff report")
    paths, windows = report["paths"], report["windows"]
    require(len({(r["event"], r["supplier"]) for r in paths}) == len(paths)
            and len(paths) == report["counts"].get("payments", 0), "missing or repeated payment")
    # Control verdicts only exist on the second (paired) pass.
    return dict(commitment=digest([game, windows, [dict(r, control=None) for r in paths]]),
                file=digest(report), counts=report["counts"])


def index_ablation(public, game, steps, uses, out, record):
    from types import SimpleNamespace
    from scripts.v21_collect import save
    from tests.bench.v22_role_ablation import response_ablation
    report = response_ablation(public, game, SimpleNamespace(rows=steps, uses=uses))
    require(report["game"] == game and report["fixed_members"] and report["causal_authority"] is False,
            "unbound response intervention")
    save(out/"response_ablation.json", report)
    file = digest(report)
    for number, item in enumerate(report["paths"], 1):
        record((20, 23, 35, 78), [], game=game, ablation=file, row=number,
               source_issue=item["source"], consumer_issue=item["consumer"])
    return dict(counts=report["counts"], file=file)


def checked_phase_routes(report, checked):
    """The independent scheduling audit replays the entire set of phase proposals."""
    routes = [dict(command=r["command"], event=r["event"], **contrast)
              for r in report["actions"] if (contrast := r["experiment"]["sealed_source_removal"])]
    require(checked["game_id"] == report["game"] and checked["actual_actions"] == len(report["actions"])
            and digest(routes) == digest(checked["phase_routes"]), "Unverified phase route")
    return dict(routes=len(routes), changed=sum(r["changed_command"] is True for r in routes))


def index_phase_consumption(public, game, steps, prefix, out, record, *, health=None, checks=None):
    """Reuse the fresh raw recheck, never links imported from the submitted report."""
    from scripts.v21_collect import save
    from tests.bench.v22_phase_consumption import review
    report = health.phases.report if health else None
    if report is None:
        report = review(public, game, steps, prefix)
    require(report["game"] == game and report["causal_authority"] is False,
            "Foreign phase review or unsupported causal authority")
    if report["status"] == "verified":
        require(report["last_prefix"] == prefix and report["counts"]["actions"] == len(steps)
                and all(all(row[k] == step[k] for k in ("step", "event", "decision", "prefix", "command", "segment"))
                        for row, step in zip(report["actions"], steps, strict=True)), "Changed phase audience")
    routes = None
    if report.get("sealed_routes") and checks is not None:
        routes = checked_phase_routes(report, json.loads(evidence_file(checks, "verify-diagnostic.json")[1]))
    save(out/"phase_consumption.json", report)
    from scripts.v22_health import identity
    file = identity(report)
    # Identifiers only. A reused definition with multiple parents does not
    # earn another dispatch, independent intervention or gain.
    for n, item in enumerate(report.get("actions", ()), 1):
        if item["phase"] or item["quotients"]:
            record((4, 7, 21, 23, 76), [], game=game, phase_consumption=file, row=n,
                   event=item["event"], payment=item["payment"], root=item["root"])
    for n, link in enumerate(report.get("lineage", {}).get("links", ()), 1):
        record((17, 19, 20, 35, 63), [], game=game, phase_consumption=file, revision=n,
               refuted=link["failure"]["use"], version=link["child"]["definition"])
    return dict(file=file, checked_sources=routes,
                **{k: v for k, v in report.items() if k not in ("actions", "lineage")})


def index_followups(report, game, record, **details):
    from tests.bench.v22_object_closure import followup_paths
    index = handoff_index(report, game)
    followups = followup_paths(report)
    index["followups"] = dict(counts=followups["counts"], sha256=digest(followups))
    # These are addresses into a verified chain, not new calls, action
    # payments or experiments. Keep all per-facet denominators unchanged.
    for path in followups["paths"]:
        tasks = [20]
        if path["role"] == "positive":
            tasks.append(23)
        if path["comparison"]:
            tasks.extend((27, 32, 78))
        record(tasks, [], game=game, followup=path, handoff_file=index["file"], **details)
    return index


def fork_batch(root, status, record, destination):
    import sys
    sys.path[:0] = [str(ROOT), str(ROOT/"scripts"), str(ROOT/"python/src")]
    from tests.bench.v22_fork_review import review
    from tests.bench.v22_object_closure import close_game, coverage, verified_handoffs
    from scripts.v22_collection_io import check_reference_contract, verify_health_references

    def verified(directory, name):
        return json.loads(evidence_file(directory, name)[1])

    manifest = verified(root, "manifest.json")
    source = Path(status["summary"]["source"]).resolve(strict=True)
    evidence, short = stage(source)
    archive = verified(source, "manifest.json")
    launch = archive["launch"]
    final = verified(source, "captures/collection-end.json")
    rows = final["rows"]
    batch = verified(source, "checks/batch/summary.json")
    require(evidence["stage"] == "public50" and launch["budget"] == 50 and
            launch["commit"] == evidence["build"] == status["summary"]["public_commit"] and
            short["summary"]["games"] == len(rows) == 25 and archive["games"] == manifest["games"] == launch["games"]
            and batch["complete"] is True and batch["launch_identity"] == launch == final["ending"] ==
            verified(source, "captures/collection-start.json") and rows == verified(source, "checks/collection.json")
            and short["ended_ns"] < status["started_ns"], "unbound intervention source")
    check_reference_contract(launch)
    verify_health_references(source, rows, launch)
    server = {"config": "config/bench_server.toml", "code": "python/src/tddesc_env/serve.py"}
    code = snapshot(manifest["verifier"]["commit"], server.values())
    expected = {key: sha256(code[path]).hexdigest() for key, path in server.items()}
    sdk = {"arc-agi": launch["official"]["toolkit"], "arcengine": launch["official"]["engine"]}
    for game in launch["games"]:
        start = verified(root, game+"/start.json")
        require(start["servers"] == expected and start["sdk"] == sdk, "different intervention environment")
    paths, handoffs = [], {}
    attempts = {job["game"]: Path(job["public"]) for job in verified(root, "schedule.json")["attempts"]}

    def collect(*args):
        item = close_game(*args)
        item["handoffs"] = verified_handoffs(*args)
        if launch.get("effect_review_version") == 1:
            from scripts.v22_goal_trials import review_interventions
            item["goal_effects"] = review_interventions(root/args[0], attempts[args[0]], *args)
        handoffs[item["game"]] = index_followups(item["handoffs"], item["game"], record, public=evidence)
        paths.append(item)

    actual = review(root, status, source, launch, rows, manifest["config"]["stages"], on_game=collect)
    totals = coverage(paths, budget=manifest["config"]["stages"]["public50"])
    require(totals["counts"]["actions"] == short["summary"]["selected"]
            and totals["counts"]["connected"] == actual["connected"]
            and totals["counts"]["reissued"] == actual["reissued"], "object path count mismatch")
    destination.mkdir()
    sources = {}
    for item in paths:
        data = (json.dumps(item, ensure_ascii=False, indent=2)+"\n").encode()
        key = item["game"]
        require(Path(key).name == key and key not in (".", ".."), "invalid game path")
        (destination/(key+".json")).write_bytes(data)
        sources[key] = sha256(data).hexdigest()
    closure = dict(source=str(source), destination=str(destination), public_build=evidence["build"], handoffs=handoffs,
                   verifier_build=manifest["verifier"]["commit"], schedule=actual["schedule"], files=sources,
                   parent={key: evidence[key] for key in ("manifest", "status")},
                   **totals)
    (destination/"summary.json").write_text(json.dumps(closure, indent=2)+"\n")
    details = dict(public=evidence, schedule=actual["schedule"], pairs=actual["arms"]//2,
                   comparable=actual["all"]["comparable"], verified=actual["verified_prefix"],
                   different=actual["divergent_prefix"], selected_reproduced=actual["selected_reproduced"],
                   changed=actual["changed"], connected=actual["connected"], reissued=actual["reissued"],
                   object_paths=digest(closure))
    record((75, 76), ["independent"], **details)
    if actual["exercised"]:
        record((25, 26, 27, 78), ["intervention"], **details)
    if actual["connected"]:
        record((18, 32), ["intervention"], **details)
    return closure


def transfer_batch(root, status, record):
    import sys
    sys.path[:0] = [str(ROOT), str(ROOT/"scripts"), str(ROOT/"python/src")]
    from tests.bench.v22_transfer_review import check

    original = Path(status["summary"]["source"]).resolve(strict=True)
    source, original_status = stage(original)
    require(source["stage"] == "public300" and original_status["ended_ns"] < status["started_ns"],
            "transfer requires a completed earlier long collection")
    checked = check(root, original)
    require(checked["commit"] == source["build"] and checked["games"] == 25, "different paired solver")
    sealed = checked["counts"]["sealed"]
    details = dict(source_manifest=source["manifest"], receipts=status["summary"]["digest"],
                   actions=checked["actions"], aligned=checked["aligned"],
                   unmatched=checked["unmatched"], forecast_change=checked["forecast_change"])
    record((62, 75, 76), ["independent"], **details)
    transfer_sources(sealed, details, record)
    if checked.get("transfer_effects"):
        for k, table in checked["transfer_effects"]["tasks"].items():
            record((int(k),), ["independent"], readings=table["rates"], **details)
    return {key: source[key] for key in ("manifest", "status")}


def transfer_sources(sealed, details, record):
    # Older audits did not distinguish earlier levels from different games.
    # In that case leave the cross-game question open.
    require(("game_queries" in sealed) == ("game_used" in sealed), "incomplete cross-game source census")
    queries, used = sealed.get("game_queries", 0), sealed.get("game_used", 0)
    require(type(queries) is type(used) is int and 0 <= used <= queries <= sealed["trials"]
            and used <= sealed["compared"], "invalid cross-game source census")
    if sealed["trials"]:
        record((62,), ["production"], queries=sealed["trials"], **details)
    if sealed["compared"]:
        record((62, 63), ["dispatch"], compared=sealed["compared"], exact=sealed["exact"],
               failed=sealed["failed"], **details)
    if queries:
        record((34,), ["production"], queries=queries, **details)
    if used:
        record((34,), ["dispatch"], compared=used, **details)


# The common authority operation never identifies its own purpose. Only
# the split, conserved mode counts from a versioned source may do so.
AUTHORITY_TASKS = {
    1: (3,), 2: (2,), 3: (4,), 4: (2,), 5: (3,), 6: (6,), 7: (4, 23, 32), 8: (18, 23), 9: (4,),
    10: (4, 42, 58), 11: (4, 24), 12: (4, 42), 13: (4, 27), 14: (4, 24), 15: (24, 27),
    16: (24, 27), 17: (24, 29), 18: (4, 29), 19: (6, 29), 20: (4, 29), 21: (4, 29),
    22: (29, 31), 23: (29, 32), 24: (24, 27), 25: (29, 32), 26: (28, 29), 27: (31, 32),
    28: (28, 39), 29: (43, 61), 30: (61,), 31: (65, 70, 73),
}
TRAFFIC_TASKS = {
    "window_review": (67, 68,), "construction_slice": (67, 68,),
    "role_pushout": (36,),
    "measure_intervals": (11,), "occupied_gap": (11,), "numeric_roles": (11,),
    "order_bounds": (33,),
    "matches": (7,), "preimage": (28, 39), "projection": (59, 69), "minima": (17,), "partitions": (17,),
    "incidence": (9, 20), "offsets": (12,), "inverse": (12, 14, 25), "rebind": (14, 22),
    "public_domain": (25, 31),
    "trial_order": (25, 31), "obligations": (21, 23), "interpret": (12, 21),
    "leaders": (31, 32), "service_plan": (29, 32), "service_order": (31, 32),
    "service_front": (31,), "deadline": (30,), "round": (32,), "duties": (5, 30, 32),
    "comparison": (26, 53), "preserve": (26, 32), "tied_probes": (25, 31, 32),
    "gain_select": (17, 53, 59, 71), "reader_policy": (12, 17, 19, 71), "fit_role": (12, 17),
    "information_orders": (31, 32, 53, 55), "history_paths": (55, 58, 59),
    "history_feedback": (8, 30, 55), "projection_review": (15, 32, 66),
    "role_witnesses": (18, 26, 32), "revision_roots": (60, 70, 73), "revision_trial": (70, 73, 74),
    "concepts": (45,), "rational_rank": (45,), "joint_search": (17, 46), "join_support": (44,),
    "integer_expressions": (49,), "wire_schedule": (37,), "producer_nodes": (64,), "window_demand": (67, 68), "window_order": (67, 68),
    "anti_unify": (56,), "unclaimed": (16,), "observation_agenda": (16,),
}


def launch_accounting(manifest):
    """Only a pre-instrumentation build may lack the new fields in its saved report."""
    verifier = manifest["verifier"]
    files = ("scripts/v22_receipts.py", "scripts/v22_acceptance.py", "scripts/v22_reflection.py",
             "julia/TddESCat/src/ActionTransport.jl")
    source = snapshot(verifier["commit"], files)
    version = None
    if b'launch["review_verification"]' in source.get(files[1], b""):
        marker = re.search(rb"^VERSION = ([0-9]+)$", source[files[2]], re.MULTILINE)
        require(marker is not None, "Missing review contract in launch sources")
        version = int(marker[1])
    modes = b'"action_cap_authority session="' in source.get(files[3], b"")
    return b'summary["native_traffic"]' in source.get(files[0], b""), version, modes


def regression_commands(data):
    """Read the measured build without executing it. Receipt names must be unique."""
    body = next(f for f in ast.walk(ast.parse(data))
                if isinstance(f, ast.FunctionDef) and f.name == "regression")
    names, julia = {}, set()

    def register(kind, name, line):
        key = "julia-"+name if kind == "jl" else name
        require(key not in names, f"Duplicate regression command {key} at lines {names.get(key)}, {line}")
        names[key] = line
        if kind == "jl":
            julia.add(key)

    for node in ast.walk(body):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "suites"
                                                for t in node.targets):
            for row in node.value.elts:
                register("jl", row.elts[0].value, row.lineno)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            f, args = node.func, node.args
        elif isinstance(node, ast.Tuple) and node.elts and isinstance(node.elts[0], ast.Attribute):
            f, *args = node.elts
        else:
            continue
        if isinstance(f.value, ast.Name) and f.value.id == "self":
            if f.attr == "protocol":
                register("run", "transport", node.lineno)
            elif f.attr in ("run", "bench", "jl") and args and isinstance(args[0], ast.Constant):
                register(f.attr, args[0].value, node.lineno)
    required = set(names)
    require({"gap", "syntax", "unittest", "compute", "transport"} <= required, "Incomplete regression commands")
    return julia, required


def command_chain(root, status, build):
    """Read the command inventory from the measured build without running its code."""
    summary = status["summary"]
    if status["stage"] == "regression":
        data = git("show", build+":scripts/v22_regression.py")
        jl, required = regression_commands(data)
        require(jl == set(summary["julia"]), "altered regression suite")
    else:
        required = {"composition", "historical-dense", "historical-fresh", "historical-restricted",
                    "member-projection", "v22_domain_prefix", "v22_role_equivalence"}
        require(json.loads(evidence_file(root, "composition/summary.json")[1])["counts"] == summary["common"]
                and json.loads(evidence_file(root, "member-projection.json")[1]) == summary["projection"],
                "changed prefix or composition counts")
    require({f.name.removesuffix(".command.json") for f in root.glob("*.command.json")} == required,
            "missing or unexpected stage command")
    seals = {}
    for name in sorted(required):
        seals[name], data = evidence_file(root, name+".command.json")
        row = json.loads(data)
        require(row["log"] == name+".log" and row["code"] == 0 and row["command"]
                and status["started_ns"] <= row["start_ns"] < row["end_ns"] <= status["ended_ns"],
                "failed or out-of-stage command "+name)
        evidence_file(root, row["log"], row["log_sha256"])
        if "result" in row:
            evidence_file(root, row["result"], row["sha256"])
        if name.startswith("julia-"):
            require(row["passed"] == summary["julia"][name] > 0
                    and any(part.endswith("tests/julia/"+name[6:]+".jl") for part in row["command"]),
                    "wrong Julia test "+name)
    return digest(seals)


def stage_result(status):
    """Link raw inputs independently of CLI order and machine-specific paths."""
    kind = status["stage"]
    summary = status["summary"]
    verdict = dict(start=status["started_ns"], end=status["ended_ns"], issues=[])
    if kind == "regression":
        required = {"julia-v21_native_projection": 84, "julia-v21_service_projection": 33,
                    "julia-v21_recursive_quotient": 60}
        if not (summary.get("gap") and summary.get("compute") and summary.get("python", {}).get("required")
                and all(summary.get("julia", {}).get(k, 0) >= n for k, n in required.items())):
            verdict["issues"].append("missing_regressions")
    elif kind == "replay":
        same = summary.get("common", {})
        if not (summary.get("archive") and same.get("commands") == 1250 and same.get("continuous") == 1235
                and summary.get("services", {}).get("prefixes") == summary.get("prefix", {}).get("steps") == 1250):
            verdict["issues"].append("incomplete_prefix")
    elif kind == "methods":
        if summary.get("committed_generations", 0) < 2 or summary.get("withdrawal_checks", 0) < 2:
            verdict["issues"].append("generation_withdrawal")
    return verdict


def release(build, stages):
    """Assess sealed experiment chains, never grant a new program control."""
    chain = ("regression", "replay", "public50", "intervention", "public300", "transfer")
    required = dict(m1=chain[:4], m2=chain + ("methods", "readers", "derived", "refine", "constructions"))
    verdict = {}
    for phase, names in required.items():
        issues, links = [], {}
        previous = None
        reference = None
        for kind in names:
            rows = [s for s in stages if s["stage"] == kind and s["build"] == build]
            if len(rows) != 1:
                issues.append(kind + ("/ambiguous" if rows else "/missing"))
                continue
            row, = rows
            links[kind] = {k: row[k] for k in ("manifest", "status")}
            if not row.get("scope"):
                issues.append(kind+"/missing_scope")
            elif reference is None:
                reference = row["scope"]
            elif row["scope"] != reference:
                issues.append(kind+"/different_scope")
            if kind in chain:
                if previous is not None and row["start"] <= previous["end"]:
                    issues.append(kind+"/out_of_order")
                previous = row
            parent = {"intervention": "public50", "transfer": "public300"}.get(kind)
            if parent and (parent not in links or links[parent] != row.get("parent")):
                issues.append(kind+"/wrong_parent")
            if kind == "intervention":
                reference_run = next((s for s in stages if s["stage"] == "public50" and s["build"] == build), {})
                actual, expected = row.get("handoffs", {}), reference_run.get("handoffs", {})
                if (len(expected) != 25 or set(actual) != set(expected) or any(r["commitment"] != expected[g]["commitment"]
                                                       for g, r in actual.items())):
                    issues.append("intervention/different_handoffs")
            if kind in ("refine", "constructions"):
                source = next((s for s in stages if s["stage"] == "derived" and s["build"] == build), None)
                if not (source and source.get("derivation") and row.get("derivation") == source["derivation"]
                        and row["start"] > source["end"]):
                    issues.append(kind+"/wrong_derivation")
            issues.extend(kind+"/"+reason for reason in row["issues"])
        verdict[phase] = dict(eligible=not issues, issues=issues, seals=links, scope=reference)
    return verdict


def original_payments(root, row, launch, batch):
    from scripts.v14_public_validation import read_diagnostic_report
    from scripts.v21_capture_identity import original_case, require_original
    from scripts.v22_window_archive import verify as verify_windows

    game = row["game"]
    case = root/"captures"/game
    report = read_diagnostic_report(case)
    original = original_case(case, game, launch, report=report)
    env = report["environment_run"]
    del report
    require_original(original, game, launch["budget"], row)
    verify_windows(root/"checks"/game, launch, row)
    target = case/game/("transport-retry" if original["selected"] == "transport-retry" else "")/"public"
    if launch.get("category_progress_version") == 1:
        from tests.bench.v22_action_category_progress import measured_run
        measured = measured_run(target, root/"checks"/game, game)
        require(measured == row["category_measurements"] and measured["actions"] == row["receipts"]["actions"]
                and measured["events"] == measured["actions"] + row["receipts"]["resets"],
                "changed category measurements or selected prefix")
    attempts = original["attempts"]
    selected = attempts[-1]["charged_actions"]
    earlier = sum(a["charged_actions"] for a in attempts[:-1])
    saved = batch["games"][game]
    require(target.resolve(strict=True) == Path(row["public"]).resolve(strict=True)
            and saved["actions"] == selected == row["receipts"]["actions"]
            and saved["diagnostic"]["earlier_charges"] == earlier
            and saved["state"] == env["state"] and saved["win"] is env["scorecard_win"]
            and saved["peak"] == env["peak_levels"] == row["receipts"]["peak"]
            and saved["scorecard_sha256"] == env["scorecard_sha256"]
            and saved["levels"] == env["levels"] and saved["target_levels"] == env["target"]
            and saved["resets"] == env["resets"] == row["receipts"]["resets"]
            and json.loads(evidence_file(root, f"checks/{game}/status.json")[1]) == row,
            "changed selected attempt or earlier charges")
    return dict(selected=selected, earlier=earlier, charged=selected+earlier, attempts=len(attempts),
                unconfirmed=sum(a["unconfirmed"] for a in attempts), state=saved["state"], win=saved["win"],
                peak=saved["peak"], prefix=row["receipts"]["last_prefix"],
                windows=len(row["receipts"]["windows"]), original=digest(original))


def action_coverage(ledgers, uses, histories=()):
    """Actions and suppliers have different denominators. Expose both."""
    from scripts.v22_receipts import ratios
    counters = {a: Counter() for a in range(1, 8)}
    for rows in ledgers:
        for a, info in rows.items():
            counters[int(a)].update(info["counts"])
    for history in histories:
        seen = set()
        for row in history["chains"]:
            identity = row["event"], row["law"], tuple(row["origin"])
            if identity in seen:
                continue
            seen.add(identity)
            if row["status"] == "later":
                counters[row["action"][0]].update(later=1, later_hit=int(row["hit"] is True),
                    later_missed=int(row["hit"] is False), later_unknown=int(row["hit"] is None),
                    new_position=int("new_position" in row["strata"]), new_level=int("new_level" in row["strata"]))
        require(len(seen) == history["unique"], "Incomplete repeated-observation records")
    for use in uses:
        count = counters[use["action"][0]]
        subsequent = use["next_consumption"]
        if subsequent is not None:
            count.update(consumed=1, consumed_and_issued=int(bool(subsequent["served"])),
                         consumed_not_issued=int(not subsequent["served"]))
        else:
            count.update(no_later_use=1)
    return {a: dict(counts=dict(c), rates=ratios(c),
                    opportunity="none" if not c["menus"] else "unreported" if c["unreported_offers"] else "observed",
                    outcome="unissued" if not c["issued"] else "incomparable" if not c["continuous"] else "observed")
            for a, c in counters.items()}


def verify_launch_schedule(root, games, stamp):
    address, raw = evidence_file(root, "checks/schedule.json", stamp)
    plan = json.loads(raw)
    elapsed = plan["elapsed_ns"]
    require(address == stamp and plan["policy"] == "longest_processing_time_first"
            and set(elapsed) == set(games) and all(type(t) is int and t > 0 for t in elapsed.values()),
            "unbound launch durations")
    expected = sorted(games, key=lambda g: -elapsed[g])
    dispatch = json.loads(evidence_file(root, "checks/dispatch.json")[1])
    actual = [game for step in dispatch["decisions"] for game in step["start"]]
    require(expected == plan["order"] == actual and sorted(dispatch["completed"]) == sorted(games),
            "changed dispatch order or incomplete collection")


def public_batch(root, kind, status, record, destination):
    """Inspect every original action again, with the active verifier suite."""
    import sys
    sys.path[:0] = [str(ROOT), str(ROOT/"scripts"), str(ROOT/"python/src")]
    from scripts.v22_receipts import batch_horizon, inspect, receipt_evidence
    from scripts import v22_reflection
    from scripts import v22_health_review

    _, raw = evidence_file(root, "manifest.json")
    manifest = json.loads(raw)
    games = manifest["games"]
    launch = manifest["launch"]
    budget = int(kind.removeprefix("public"))
    summary = status["summary"]
    if "schedule" in summary or (root/"checks/schedule.json").exists():
        verify_launch_schedule(root, games, summary.get("schedule"))
    require(len(set(games)) == len(games) == summary["games"] == 25 and
            launch["commit"] == manifest["verifier"]["commit"] and launch["budget"] == budget and
            summary["planned_actions"] == 25*budget, "incorrect public coverage")
    require(json.loads(evidence_file(root, "captures/collection-start.json")[1]) == launch,
            "missing launch identity")
    from scripts.v22_collection_io import CollectionPublication, check_reference_contract, read_health, streamed
    publication = None
    if streamed(launch):
        checks = [json.loads(evidence_file(root, f"checks/{game}/status.json")[1]) for game in games]
        publication = CollectionPublication(root, launch, checks)
        end = publication.closing(root/"captures", launch)
    else:
        end = json.loads(evidence_file(root, "captures/collection-end.json")[1])
        checks = json.loads(evidence_file(root, "checks/collection.json")[1])
    require(end["ending"] == launch and checks == end["rows"] and [r["game"] for r in checks] == games,
            "different public collection")
    total = 0
    reviewed, ledgers, usages, histories = [], [], [], []
    payments, handoffs = {}, {}
    version = launch.get("review_verification")
    from scripts.v22_phase_contract import availability_for_launch, contract_for_launch, projection_for_launch
    from scripts.v22_fibre_contract import contract_for_launch as methods_for_launch
    methods_for_launch(launch)
    strict_regions = contract_for_launch(launch)
    strict_projection = projection_for_launch(launch)
    strict_availability = availability_for_launch(launch)
    sealed_readers = b'def receipt_evidence(' in git("show", launch["commit"]+":scripts/v22_receipts.py")
    has_traffic, expected_version, require_modes = launch_accounting(manifest)
    collector = git("show", launch["commit"]+":scripts/v22_acceptance.py") if version is not None else b""
    observed = b'launch["step_health_version"]' in collector
    check_reference_contract(launch, collector)
    phase_observed = observed and b"class PhaseReview:" in git(
        "show", launch["commit"]+":scripts/v22_health_review.py")
    relation_observed = observed and b"self.relations = RelationReview(" in git(
        "show", launch["commit"]+":scripts/v22_health_review.py")
    effect_review = observed and b'launch["effect_review_version"] = 1' in git(
        "show", launch["commit"]+":scripts/v22_acceptance.py")
    require(launch.get("effect_review_version") == (1 if effect_review else None), "unbound effect review")
    measured_reads = observed and b'launch["read_health_version"] = 1' in git(
        "show", launch["commit"]+":scripts/v22_acceptance.py")
    require(launch.get("read_health_version") == (1 if measured_reads else None), "unbound read health contract")
    timed_categories = observed and b'launch["category_progress_version"] = 1' in git(
        "show", launch["commit"]+":scripts/v22_acceptance.py")
    require(launch.get("category_progress_version") == (1 if timed_categories else None),
            "missing or unbound category progress contract")
    require(observed == ("step_health" in summary) and launch.get("step_health_version") ==
            (v22_health_review.VERSION if observed else None), "unbound step health")
    require(version == expected_version and (version is not None) == ("reflection" in summary),
            "Unbound independent review launch")
    closed = observed and b'collection_evidence=file_digest(' in git(
        "show", launch["commit"]+":scripts/v22_acceptance.py")
    require(("collection_evidence" in summary) == closed, "unbound independent collection")
    if closed:
        from scripts.v22_case_review import source_bytes, verify_schedule
        from scripts.v22_evidence_effects import verify_collection
        workers = status["workers"]
        current = b'extra["closed_reviews"]' in git("show", launch["commit"]+":scripts/v22_acceptance.py")
        require(type(workers) is int and workers > 0 and
                ("closed_reviews" in summary) == (current and workers > 1), "unbound closed review schedule")
        if current and workers > 1:
            stamps = summary["closed_reviews"]
            require(set(stamps) == {"native", "attempts"}
                    and json.loads(evidence_file(root, "checks/manifest.json")[1])["workers"] == workers,
                    "changed closed review worker count")
            sizes = {game: source_bytes(root/"captures", game) for game in games}
            previous = status["started_ns"]
            for key, path in (("native", "checks/batch/native-review.json"), ("attempts", "checks/attempt-review.json")):
                address, raw = evidence_file(root, path, stamps[key])
                require(address == stamps[key], "missing closed review seal")
                previous = verify_schedule(json.loads(raw), sizes, workers, manifest["config"]["resources"],
                                           previous, status["ended_ns"])
        expected = json.loads(evidence_file(root, "checks/collection-evidence.json", summary["collection_evidence"])[1])
        require(expected == verify_collection(root, checks, launch=launch, jobs=workers) and expected["status"] == "verified",
                "missing or different evidence collection")
        record((75,), ["independent"], seal=summary["collection_evidence"], readings=expected["rates"])
    if version is not None:
        batch = (publication.read_batch() if publication is not None
                 else json.loads(evidence_file(root, "checks/batch/summary.json")[1]))
        require(batch["complete"] is True and batch["launch_identity"] == launch and
                batch["commit"] == launch["commit"] and batch["budget"] == budget
                and set(batch["games"]) == set(games), "unbound public batch")
    readings = []
    for row in checks:
        game = row["game"]
        if version is not None:
            payments[game] = original_payments(root, row, launch, batch)
        public = Path(row["public"]).resolve(strict=True)
        require(public.is_relative_to(root/"captures"/game), "foreign public ledger")
        out = destination/game
        health = v22_health_review.Review(public, manifest["config"]["stages"]["diagnosis"]) if observed else None
        actual = inspect(public, out, require_projections=True, require_native=True, require_modes=require_modes,
                         strict_regions=strict_regions, strict_projection=strict_projection,
                         strict_availability=strict_availability,
                         **(dict(health_review=health) if observed else {}))
        if observed:
            verified = health.finish(actual)
            if not measured_reads:
                verified.pop("read_methods", None)
            if relation_observed:
                require("relations" in verified, "Missing relation review")
            else:
                verified.pop("relations", None)
            if not phase_observed:
                # Collections predating the paid phase join retain their original contract.
                verified.pop("phase_consumption", None)
            else:
                require("phase_consumption" in verified, "Missing phase review")
            stored = read_health(root, row, launch)
            require(verified == stored, "changed game health")
            row = dict(row, health=stored)
            readings.append(row)
        saved = json.loads((out/"summary.json").read_bytes())
        if sealed_readers:
            original = root/"checks"/game/"receipts"
            require(saved.get("receipt_evidence") == receipt_evidence(original)
                    and json.loads(evidence_file(original, "summary.json")[1]) == row["receipts"],
                    "changed observation, use, withdrawal, history or handoff receipts")
        else:
            saved.pop("receipt_evidence", None)
        if not has_traffic:
            saved.pop("native_traffic", None)
        require(saved == row["receipts"] and actual["game"] == game and actual["actions"] > 0 and
                actual["authority"]["actions"] == actual["actions"], "inconsistent public recheck")
        steps = json.loads((out/"steps.json").read_bytes())
        uses = json.loads((out/"uses.json").read_bytes())
        details = dict(game=game, root=str(public), evidence=str(out), prefix=actual["last_prefix"],
                       commitments=actual["commitments"], steps=sha256((out/"steps.json").read_bytes()).hexdigest())
        total += actual["actions"]
        for step in steps:
            probe = step.get("position_recovery")
            if probe is not None and probe["scopes"]:
                facets = ["production", "independent"]
                if probe["feedback"] is not None:
                    facets.append("dispatch")
                record((41,), facets, **details, event=step["event"], before=step["before"],
                       decision=step["decision"], position=probe)
        if version is not None:
            links = json.loads(evidence_file(out, "handoffs.json")[1])
            handoffs[game] = index_followups(links, game, record, prefix=actual["last_prefix"])
            require(links["counts"]["actions"] == len(steps) and len(links["paths"]) == len(uses),
                    "handoff action or supplier denominator")
            handoffs[game]["ablation"] = index_ablation(public, game, steps, uses, out, record)
            handoffs[game]["phase_consumption"] = index_phase_consumption(
                public, game, steps, actual["last_prefix"], out, record, health=health, checks=root/"checks"/game)
            details["handoffs"] = handoffs[game]["file"]
            ledgers.append(actual["by_action"])
            usages.extend(uses)
            histories.append(json.loads((out/"law_history.json").read_bytes()))
            result = v22_reflection.review(public, root/"checks"/game, launch, actual, out/"reflection.json",
                                           health=row.get("health"))
            audit = json.loads(evidence_file(root, "checks/"+game+"/reflection.json")[1])
            require(result == row["reflection"] and audit == json.loads((out/"reflection.json").read_bytes()),
                    "Changed independent review or outcomes")
            reviewed.append(result)
            record((77,), ["independent"], review=result, **details)
            if result["advanced_rechecks"]:
                record((77,), ["production"], rechecks=result["advanced_rechecks"], **details)
            if "controls" in result:
                control = result["controls"]
                record((67, 68), ["independent"], controls=control, report=result["report"], **details)
                if control.get("computation"):
                    record((68,), ["production"], reordered=control["computation"], **details)
                if control.get("command"):
                    record((68,), ["production", "dispatch"], changed=control["command"], **details)
                if control.get("resumed"):
                    record((67,), ["production", "dispatch"], resumed=control["resumed"], **details)
        if "native_traffic" in actual:
            traffic = actual["native_traffic"]
            for mode, metrics in sorted(traffic.get("authority_modes", {}).items()):
                require(require_modes and int(mode) in AUTHORITY_TASKS, "Unbound authority accounting")
                record(AUTHORITY_TASKS[int(mode)], ["kernel"], operation="authority", mode=int(mode), measures=metrics,
                       log=traffic["log_sha256"], uncovered=traffic["uncovered"], **details)
            for op, metrics in sorted(traffic["operations"].items()):
                if op in TRAFFIC_TASKS:
                    record(TRAFFIC_TASKS[op], ["kernel"], operation=op, measures=metrics,
                           log=traffic["log_sha256"], uncovered=traffic["uncovered"], **details)
        record((1, 2, 3, 25, 76), ["production", "dispatch", "independent"], actions=len(steps), **details)
        for tasks, selected in (
            ((14,), [r for r in steps if r["action"][0] == 6]),
            ((7, 23), [r for r in steps if r["boundary"] == "continuous"]),
            ((31, 32), [r for r in steps if r["comparisons"]]),
        ):
            if selected:
                record(tasks, ["production", "dispatch"], commands=[r["command"] for r in selected], **details)
        failed = [r["command"] for r in steps if r["refused"]]
        if failed:
            record((4, 23, 32), ["withdrawal"], commands=failed, **details)
        if actual["authority"]["withdrawn"]:
            record((2, 4), ["withdrawal"], count=actual["authority"]["withdrawn"], **details)
        if actual["authority"].get("screened"):
            record((4, 31), ["withdrawal"], grants=actual["authority"]["screened"], **details)
        if actual["authority"].get("recovered"):
            record((6,), ["production"], recovered=actual["authority"]["recovered"], **details)
        if uses:
            record((9, 12, 17, 23), ["production", "dispatch"], uses=digest(uses), groups=len(uses), **details)
            if any(r["next_consumption"] for r in uses):
                record((20,), ["production"], uses=digest(uses), count=actual["consumption"], **details)
    require(total == summary["selected"], "inconsistent aggregate public actions")
    if observed:
        captured = json.loads(evidence_file(root, "checks/health.json", summary["step_health"])[1])
        require(captured == v22_health_review.batch_health(readings, formal=effect_review) and
                captured["capabilities"]["contract"] == launch["step_health_contract"], "changed step health batch")
    if version is not None:
        report = json.loads(evidence_file(root, "checks/reflection.json")[1])
        require(v22_reflection.aggregate(reviewed) == summary["reflection"] == report["summary"]
                and not report["missing"] and report["games"] == dict(zip(games, reviewed, strict=True)),
                "Changed reflection coverage")
        lengths = batch_horizon(games, budget, payments)
        charged = sum(r["charged"] for r in payments.values())
        require(charged == batch["charged_actions"] == summary["actual"] and total == batch["actions"]
                and sum(r["win"] for r in payments.values()) == batch["wins"] == summary["wins"]
                and charged == lengths["charged"] and total == lengths["selected"], "changed batch charges")
        versioned = b"lengths = batch_horizon(" in git("show", launch["commit"]+":scripts/v22_acceptance.py")
        if versioned:
            require(summary.get("lengths") == lengths and summary["full_horizon"] is lengths["full_horizon"],
                    "changed per-game horizons")
        else:
            require("lengths" not in summary and (charged == 25*budget) is summary["full_horizon"],
                    "changed original charge summary")
        counters = report["summary"]["counts"]
        issues = []
        if not lengths["full_horizon"]:
            issues.append("short_horizon")
        if (any(r["unconfirmed"] or r["windows"] != (r["selected"]+4)//5 for r in payments.values())
                or report["summary"]["statuses"].get("violated") or counters["missing_windows"]
                or counters["terminal_pending"] or counters["actions"] != total
                or counters["computed"] != counters["windows"]
                or counters["windows"] != sum(r["windows"] for r in payments.values())):
            issues.append("incomplete_review")
        return dict(issues=issues, payments=payments, handoffs=handoffs,
                    by_action=action_coverage(ledgers, usages, histories),
                    step_health=dict(digest=summary["step_health"], rates=captured["rates"],
                                     coverage=captured["capabilities"]["groups"]) if observed else None,
                    windows=counters["windows"], selected=total, charged=charged,
                    lengths=lengths, early_wins=lengths["early_wins"])
    return dict(issues=["missing_reflection"])


def integration_notes(folder, build):
    """Link unsealed local diagnostics without crediting a production build."""
    import ast
    root = folder.resolve(strict=True)
    evidence = {}

    def read(file):
        seal, data = evidence_file(root, file)
        evidence[file] = seal
        return data

    # A pushed head is a reference, not an attestation at process start.
    require(any(line.startswith(build+"\trefs/heads/") for line in read("push.log").decode().splitlines()),
            "different integration push")
    source = snapshot(build, ["scripts/v21_action_category.py"])["scripts/v21_action_category.py"]
    operations, = [ast.literal_eval(node.value) for node in ast.parse(source).body if
                   isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "ACTION_OPERATIONS"
                                                        for t in node.targets)]
    require("authority" in operations, "archived operation set predates native issue")
    suites = {}
    for name in ("v22_commitment", "v22_transfer", "v22_kernel", "authority/julia"):
        data = read(name+".log")
        sections = re.findall(rb"\|\s*(\d+)\s+(\d+)\s+[\dm.]+s\s*$", data, re.M)
        require(sections and all(n == k for n, k in sections) and
                (name == "authority/julia" or b"Exit status: 0" in data), "incomplete local trial")
        suites[name] = sum(int(n) for n, _ in sections)
    fault = json.loads(read("fault.json").splitlines()[-1])
    audit = fault["audit"]
    for mode in ("coordinates", "drop"):
        base = "authority/"+mode+"/"
        paths = [x["path"] for x in json.loads(read(base+"network.json")) if x.get("backend_executed")]
        actions = ["/api/cmd/ACTION6", "/api/cmd/RESET", "/api/cmd/ACTION7"] if mode == "coordinates" else [
            "/api/cmd/ACTION1"]
        suffix = ["/api/scorecard/close"] if mode == "coordinates" and audit.get("card_closed") == 1 else []
        if suffix:
            card = json.loads(read(base+"public/commands/c000000006.json"))
            require(card["kind"] == "close_scorecard" and card["path"] == suffix[0] and
                    card["completion"] == "confirmed" and "dispatch" not in card, "unbound scorecard close")
        require(paths == fault["network"][mode] == ["/api/scorecard/open", "/api/cmd/RESET", *actions, *suffix],
                "unexpected loopback transmission")
        public = base+"public/"
        contract = json.loads(read(public+"learning/session.json"))["native_action_category"]
        require(contract["operations"] == operations and contract["protocol"] == 22,
                "archived trial has a different operation set")
        for i, path in enumerate(actions, 3):
            slot = f"c{i:09d}"
            command = json.loads(read(public+"commands/"+slot+".json"))
            issue = json.loads(read(public+"learning/authority/issued/"+slot+".json"))
            close = json.loads(read(public+"learning/authority/closed/"+slot+".json"))
            require(command["path"] == path and command["command_id"] == issue["slot"] == close["slot"] == slot
                    and command["request_sha256"] == issue["request"] == sha256(command["request_body"].encode()).hexdigest()
                    and 0 < issue["freeze"] < issue["review"] < issue["issue"], "detached local command")
            if mode == "drop":
                require(command["completion"] == "outcome_unknown" and close["reply"] == [5, 3, 1, 0]
                        and close["event"] is None, "missing local quarantine")
            else:
                require(command["completion"] == "confirmed" and close["event"] == command["event_id"]
                        and close["response"] == command["response_blob"], "different local receipt")
    require(audit["counterexamples"] > 0 and audit["withdrawn"] == audit["recovered"] == audit["quarantined"] == 1,
            "missing local counterexamples")
    verdict = json.loads(read("verdict.log"))
    raw = json.loads(read("out.json"))
    require(verdict["results"] == raw["verdict"]["operational"] and verdict["rejected"] > 0 and
            verdict["invalid_replacements"] > 0, "mismatched local operational audit")
    return dict(root=str(root), pushed=build, launch="unsealed", tests=suites, audit=audit, evidence=evidence,
                rejected=verdict["rejected"], replacements=verdict["invalid_replacements"])



FACETS = {"specialist": "专项", "independent": "独立复核", "replay": "历史重放",
          "intervention": "专门干预", "specialist_withdrawal": "专项撤证",
          "kernel": "原生调用", "production": "生产消费", "dispatch": "主路实发", "withdrawal": "主路撤证"}


def verify(build, roots, document, destination):
    from scripts import v22_capability_sources as origins

    require(build == "HEAD" or re.fullmatch("[a-f0-9]{40}", build), "supply an immutable build or HEAD")
    commit = git("rev-parse", "--verify", build+"^{commit}").decode().strip()
    data = document.read_bytes() if document else git("show", PLAN+":"+INDEX)
    items = inventory(data, commit)
    for row in items:
        row.update(evidence=[], observed=dict.fromkeys(FACETS, 0), bridges=[])
    source_bridges(items, commit)
    workplan = bind_workplan(items, (ROOT/"config/v22_workplan.json").read_bytes())
    from scripts.v22_health_catalog import load_catalog
    monitoring = load_catalog()
    for row in items:
        contract = monitoring["tasks"][row["id"]]
        row["monitoring"] = dict(review=contract["review"], rates=contract["rates"],
                                 kernel=contract["kernel"], reviewed=contract["reviewed"])
    report = dict(schema=22, plan=PLAN, contract=PIN, baseline=START, build=commit, items=items, workplan=workplan,
                  stages=[], evidence=[], object_paths=[])
    seen = set()
    for path in roots:
        root = path.resolve(strict=True)
        evidence, status = stage(root)
        require(evidence["status"] not in seen, "duplicate evidence stage")
        seen.add(evidence["status"])
        index = len(report["stages"])
        report["stages"].append(evidence)
        kind = evidence["stage"]
        evidence.update(stage_result(status))
        if kind in ("regression", "replay") and not evidence["issues"] and evidence["scope"]:
            evidence["commands"] = command_chain(root, status, evidence["build"])
        if kind == "derived":
            arms = json.loads(evidence_file(root, "outcomes.json")[1])["trials"]
            evidence["derivation"] = dict(commit=evidence["build"], source=evidence["status"],
                                          seal=status["summary"]["schedule"], arms=digest(arms))
        elif kind in origins.WRITERS:
            evidence["issued_source"] = origins.issued(evidence, status["summary"])

        def record(tasks, facets, **details):
            add_evidence(report, index, tasks, facets, **details)

        if kind == "regression":
            regression(root, status, record)
        elif kind in ("readers", "derived", "refine"):
            panel = interventions(root, kind, status["summary"], record)
            if kind == "derived":
                evidence["interventions"] = panel
        elif kind == "transfer":
            evidence["parent"] = transfer_batch(root, status, record)
        elif kind == "intervention":
            paths = fork_batch(root, status, record, destination/f"intervention-{index}")
            report["object_paths"].append(paths)
            evidence["parent"] = paths["parent"]
            evidence["handoffs"] = paths["handoffs"]
            comparison = status["summary"]
            evidence["by_action"] = comparison["by_action"]
            evidence["trials"] = {key: comparison[key] for key in ("planned", "evaluations", "unique",
                "excluded", "arms", "verified_prefix", "divergent_prefix", "selected_reproduced", "all")}
            if not paths["complete_horizon"] or not comparison["exercised"]:
                evidence["issues"].append("incomplete_intervention")
            if not paths["counts"]["later_moved_primary_hit"] and not paths["counts"]["rebound_hit"]:
                evidence["issues"].append("missing_object_rebinding")
        elif kind in ("public50", "public300"):
            evidence.update(public_batch(root, kind, status, record, destination/f"public-{index}"))
        else:
            supplemental(root, kind, status["summary"], record)
    origins.link(report["stages"])
    for row in items:
        row["unknown"] = [facet for facet, count in row["observed"].items() if not count]
        row["previous"] = [key for key in row["evidence"]
                           if report["evidence"][key].get("public", {}).get(
                               "build", report["stages"][report["evidence"][key]["source"]]["build"]) != commit]
    report["release"] = release(commit, report["stages"])
    report["summary"] = dict(owners=OWNERS, locators=Counter(row["locator"]["state"] for row in items),
                             bridges=sum(bool(row["bridges"]) for row in items),
                             observed={k: sum(bool(r["observed"][k]) for r in items) for k in FACETS},
                             previous=sum(bool(r["previous"]) for r in items))
    return report


def action_tables(stages):
    rows = []
    for i, stage_row in enumerate(stages):
        if not stage_row.get("by_action"):
            continue
        rows += ["", f"## 证据 {i} 的逐动作核对", ""]
        if stage_row.get("step_health"):
            health = stage_row["step_health"]
            rows += ["| 逐步复核 | 命中 | 可比机会 | 比率 |", "|---|---:|---:|---:|"]
            for key, label in (("local_multi", "局部多格全对"), ("final_multi", "最终多格全对"),
                               ("stable_group", "原点再次稳定"), ("translated", "换位全组命中"),
                               ("programs", "采用算子命中"), ("program_retry", "失败后同算子再试命中"),
                               ("control", "局部控制"), ("control_and_frame", "控制且整屏正确"),
                               ("prefix_valid", "计划成员和参照到位"), ("goal_due", "到期计划目标兑现")):
                score = health["rates"].get(key)
                if not score or not score["trials"]:
                    rows.append(f"| {label} | 未知 | 0 | 未知 |")
                else:
                    rows.append(f'| {label} | {score["hits"]} | {score["trials"]} | {score["rate"]:.2%} |')
            rows += ["", "同批每项验收原文、关联读数、待做检查及各游戏原始分母见该批 checks/health.json。", ""]
        if stage_row["stage"] == "intervention":
            t = stage_row["trials"]
            rows += [f"父批次清单 `{stage_row['parent']['manifest']}`，状态 `{stage_row['parent']['status']}`。",
                     f"计划 {t['planned']} 条，排除 {t['excluded']} 条，实际评价 {t['evaluations']} 条，"
                     f"按同一前缀、双路命令及目标去重 {t['unique']} 条。物理派发 {t['arms']} 臂，"
                     f"已核前缀 {t['verified_prefix']}，分歧前缀 {t['divergent_prefix']}。",
                     "置信区间按游戏整组重采样。差值为仅获选命中率减去仅备选命中率。", "",
                     "| 动作 | 可比 | 不可比 | 仅获选 | 仅备选 | 均命中 | 差值 | 95% 区间 |",
                     "|---|---:|---:|---:|---:|---:|---:|---|"]
            for a in range(1, 8):
                item = stage_row["by_action"][str(a)]
                counts = Counter(item["counts"])
                interval = item["interval95"]
                delta = "无可比" if item["delta"] is None else f"{item['delta']:.4f}"
                bounds = "不足" if interval is None else f"{interval[0]:.4f} 至 {interval[1]:.4f}"
                rows.append(f"| ACTION{a} | {item['comparable']} | {counts['incomparable']} | "
                            f"{counts['selected_only']} | {counts['alternative_only']} | {counts['both']} | "
                            f"{delta} | {bounds} |")
            continue
        rows += [f"实选 {stage_row['selected']} 次，含早期尝试共支出 {stage_row['charged']} 次，"
                 f"复核 {stage_row['windows']} 个五步或尾窗。提前获胜 {len(stage_row['early_wins'])} 款。",
                 "菜单和签发按动作计，参数和提议按实例计，对象按供应者计。"
                 "未报参数、没有机会和未签发分列。连续可比不含隔离边界。", "",
                 "| 动作 | 菜单 | 未报 | 参数 | 提议 | 就绪 | 未选菜单 | 签发 | 冻结 | 连续 | 非空全对/非空 | 整组命中/可比 | 改选 | 后续使用/再发 |",
                 "|---|" + "---:|"*13]
        for a, data in sorted(stage_row["by_action"].items()):
            c = Counter(data["counts"])
            rows.append(f"| ACTION{a} | {c['menus']} | {c['unreported_offers']} | {c['legal']} | {c['offered']} | "
                        f"{c['ready']} | {c['unselected']} | {c['issued']} | {c['sealed']} | {c['continuous']} | "
                        f"{c['exact_nonempty']}/{c['nonempty']} | {c['object_hits']}/{c['object_compared']} | "
                        f"{c['object_changed']} | {c['consumed']}/{c['consumed_and_issued']} |")
        rows += ["", "重复观测按同款内事件、规律和绑定原点去重。再次观测不能自动获得因果或迁移资格。", "",
                 "| 动作 | 静止 | 延迟 | 复原 | 空步误写 | 整组未知 | 再观测 | 命中 | 失败 | 未知 | 新位置 | 新关卡 |",
                 "|---|" + "---:|"*11]
        for a, data in sorted(stage_row["by_action"].items()):
            c = Counter(data["counts"])
            values = [c[k] for k in ("static", "delayed", "recovered", "false_empty", "object_unknown",
                                     "later", "later_hit", "later_missed", "later_unknown", "new_position", "new_level")]
            rows.append(f"| ACTION{a} | " + " | ".join(map(str, values)) + " |")
    return rows


def render(report):
    labels = list(FACETS.values())
    out = ["# V22 逐项证据索引", "", "构建 `"+report["build"]+"`", "",
           "各列为本构建可回查的证据条数，一份试验可关联多项。未知包括未观察到机会或尚未复核的情形。"
           "主路只收录正式批次重新核验的动作。专项、历史重放、独立干预及其他构建的证据各自单列。", "",
           "原生调用按签发会话中的操作种类和游戏计数，具体请求数、传输量和缺测命令见明细。不能据此归因某一步的控制增益。", "",
           "源码定位只表示在构建中找到对应入口，不能证明迁移已完成。各项仍须对照第 06 篇反例验收。", "",
           "| 能力 | 目标归属 | 源码接入点 | "+" | ".join(labels)+" | 未封存专项 | 其他构建 |",
           "|"+"---|"*(len(labels)+5)]
    for r in report["items"]:
        counts = [str(value) if value else "未知" for value in r["observed"].values()]
        bridges = "、".join(p["name"] for p in r["bridges"]) or "待核"
        name = r["id"]+" "+r["name"].split("（")[-1].rstrip("）")
        out.append("| "+" | ".join([name, r["owner"], bridges, *counts, str(len(r.get("unsealed", ()))), str(len(r["previous"]))])+" |")
    plan = report["workplan"]
    out += ["", "## 两个里程碑的交接与验收", "",
            f"补充计划 `{plan['source']}`，源码审查基线 `{plan['reviewed_build']}`。",
            "下表的任务归属和范畴关联来自固定计划。每组及各能力的进一步验收条件保存在逐项明细中。"
            "实际生产、反馈与再用须按同一构建逐笔核对。", "",
            "| 里程碑 | 工作组 | 能力数 | 原编号 | 后继要求 |", "|---|---|---|---|---|"]
    for phase, slots in plan["milestones"].items():
        for slot in slots:
            nums = "、".join(f"{i:02d}" for i in slot["tasks"])
            out.append(f"| {phase} | {slot['name']} | {len(slot['tasks'])} | {nums} | {slot['handoff']} |")
    out += ["", "### 二十组范畴能力", "",
            "| 组别 | 审查时程度 | 关联能力 | 独立验收 |", "|---|---|---|---|"]
    for category in plan["categories"]:
        nums = "、".join(f"{i:02d}" for i in category["tasks"])
        out.append(f"| {category['id']} {category['name']} | {category['level']} | {nums} | {category['check']} |")
    for source in report["stages"]:
        if not source.get("handoffs"):
            continue
        totals = sum((Counter(item["counts"]) for item in source["handoffs"].values()), Counter())
        out += ["", "### 对象问题逐次交接", "",
                f"阶段 `{source['stage']}`，构建 `{source['build']}`，分批列示。"
                f"按同一动作内的问题去重共 {totals['questions']} 项，签发供应者 {totals['payments']} 条。"
                f"主签 {totals['primary']} 条，联合签发 {totals['secondary']} 条。"
                f"确认 {totals['confirmed']} 条，反证 {totals['refuted']} 条，未知 {totals['unknown']} 条。",
                f"后续直接使用答案 {totals['reused']} 条，按游戏及后续事件去重 {totals['unique_later_events']} 次。"
                f"其中反例作为后续依据 {totals['refutation_reused']} 条，保持对照 {totals['refutation_as_contrast']} 条。"
                f"修正输出后再次实签且整组符合 {totals['corrected_hit']} 条，去重 {totals['unique_corrected_events']} 次。"
                f"另有 {totals['split_evidence']} 条反例在后续同次签发中拆分为互不重叠的完整证据，"
                f"对应 {totals['unique_split_events']} 个不同后续事件。来源变化不能证明语义修订，"
                "实签命中仍须单独核对移除实验。"]
        if all("followups" in item for item in source["handoffs"].values()):
            fresh = sum((Counter(item["followups"]["counts"]) for item in source["handoffs"].values()), Counter())
            out += [f"后续签发能按原问题、程序与来源核对 {fresh['links']} 条，其中修正答案后再签 {fresh['corrected']} 条。",
                    f"在后续签发本身有独立可比且复现的双路干预 {fresh['compared']} 条，"
                    f"仅获选命中 {fresh['selected_only']} 条。其中修正答案后仅获选命中 "
                    f"{fresh['corrected_selected_only']} 条，去重为 {fresh['unique_corrected_selected_events']} 个实发事件、"
                    f"{fresh['unique_corrected_selected_pairs']} 个双路计划。"
                    "此对照评估该次决策，单独移除某条知识的贡献仍需另验。"]
        if source["handoffs"] and all("ablation" in item for item in source["handoffs"].values()):
            cut = sum((Counter(item["ablation"]["counts"]) for item in source["handoffs"].values()), Counter())
            out += [f"固定对象与绑定，逐份撤去原响应并重算读数。{cut['sources']} 次被反驳签发进入了"
                    f"{cut['consumers']} 次后续签发的输入，共 {cut['edges']} 条关系。"
                    f"撤源后在原问题上重现旧错误的有 {cut['restored_sources']} 次来源签发，"
                    f"按游戏和实发事件去重为 {cut['restored_events']} 步。"
                    f"在后续实签问题上，答案改变 {cut['consumer_changed']} 条。"
                    "这项对照限于局部回答，未重跑仲裁或实发。"]
        stages = [item.get("phase_consumption") for item in source["handoffs"].values()]
        if stages and all(r and r["status"] == "verified" for r in stages):
            paid = sum((Counter(r["counts"]) for r in stages), Counter())
            used = sum((Counter(r["independent"]) for r in stages), Counter())
            out += [f"相位程序实收 {paid['phase']} 次，有原反例的修订版本 {paid['repairs']} 个。"
                    f"独立再用并发出写入 {used['applications']} 次，去重为 {used['events']} 次签发。"
                    f"逐程序删项 {used['lost']} 格，按事件和帧去重 {used['positions']} 格。"
                    f"其中端点 {used['endpoint_positions']} 格，完整组合已写入相同值 {used['covered']} 格，"
                    f"有同次获支持商程序的 {used['supported_quotient']} 格。"
                    "未据此认定整机新增预测或选令收益。"]
    if "integration" in report:
        local = report["integration"]
        out += ["", "## 启动时未封存构建的专项日志", "",
                "推送记录与目标提交一致。以下记录单列，未参与逐项计数。", "",
                "目录 `"+local["root"]+"`", ""]
        out += [f"- `{name}` 共 {count} 项" for name, count in local["tests"].items()]
    for paths in report["object_paths"]:
        counts = paths["counts"]
        out += ["", "## 独立干预与实发对象链", "",
                f"实发构建 `{paths['public_build']}`，干预构建 `{paths['verifier_build']}`。",
                f"共 {paths['games']} 款，{counts['actions']} 次实际动作。逐款满 50 步为"
                + ("是。" if paths["complete_horizon"] else "否。"),
                f"早期改令、仅获选命中且复用证据再次入选 {counts['connected']} 次。"
                f"其中再次签发 {counts['reissued']} 次，再次命中 {counts['reissued_hit']} 次。"
                f"首次为重绑或后续改变绑定位置且再次作为主供应者命中 {counts['rebound_hit']} 次。",
                f"沿原始成员来源继续追踪，后续实签 {counts['later_issued']} 条，其中换位实签 {counts['later_moved']} 条，"
                f"同一次换位主签并整组命中 {counts['later_moved_primary_hit']} 条，首次满足时仅获选命令命中且复现 {counts['later_selected_only']} 条。",
                f"每款内按后续实发事件去重为 {counts['later_unique_events']} 次，按仅获选命中且复现的对照去重为 "
                f"{counts['later_unique_pairs']} 对。多条早期链可以指向同一事件。",
                f"共 {counts['refusal_steps']} 个动作发生过拒绝，涉及 {counts['retries']} 轮重选、"
                f"{counts['refused']} 条拒绝，其中对象来源 {counts['object_refusals']} 条。",
                f"逐款的成员、反例、决策、双侧回执、后续签发和拒绝顺序见 `{paths['destination']}`。"]
    out += ["", "## 联合实验证据发布检查", "",
            "只检查同一构建的证据链，不能由此授权控制或认定全部能力通过。历史证据独立保留。", ""]
    for name, check in report["release"].items():
        reason = "阶段原件齐备" if check["eligible"] else "未通过，" + "、".join(check["issues"])
        out.append(f"- {name.upper()} {reason}")
    out += action_tables(report["stages"])
    out += ["", "## 证据来源", ""]
    for i, evidence in enumerate(report["stages"]):
        out.append(f"- {i} `{evidence['build']}` `{evidence['root']}`")
    out += ["", "逐项来源、反例要求、生产与消费代码位置、原始前缀及文件摘要见同目录 `evidence.json`。"]
    return "\n".join(out)+"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", default="HEAD")
    parser.add_argument("--document", type=Path)
    parser.add_argument("--require-release", choices=["m1", "m2"])
    parser.add_argument("--integration", type=Path, help="unsealed loopback diagnostic directory")
    parser.add_argument("--stage", action="append", type=Path, default=[])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = verify(args.build, args.stage, args.document, args.output)
    if args.integration:
        report["integration"] = integration_notes(args.integration, report["build"])
        for row in report["items"]:
            row["unsealed"] = [k for k in report["integration"]["tests"] if int(row["id"]) in
                               SPECIALIST["v22_authority_trial" if k == "authority/julia" else "julia-"+k]]
    (args.output/"evidence.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    (args.output/"index.md").write_text(render(report))
    print(json.dumps(report["summary"], ensure_ascii=False))
    if args.require_release and not report["release"][args.require_release]["eligible"]:
        raise SystemExit("Incomplete " + args.require_release + " evidence chain. See index.md")


if __name__ == "__main__":
    main()
