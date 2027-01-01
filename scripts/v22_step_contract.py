"""Bind each step to the signed producer and the original observation."""
from functools import lru_cache
from hashlib import sha256

import numpy as np

from scripts.v22_operational import action, require
from tests.bench.v14_computation_process import digest

RUN = "scripts/run.jl"
SRC = "julia/TddESCat/src/"
ROUTES = {RUN: b'"step_review_version"=>(frozen ? 0 : 1)',
          SRC+"OnlineDriver.jl": b'StepReview.bind!(',
          SRC+"OnlineSession.jl": b'StepReview.settle!(',
          SRC+"CognitiveStore.jl": b'StepFollowup.verify('}
COMPONENTS = {SRC+"StepReview.jl": b'function authorize(',
              SRC+"StepFollowup.jl": b'function settle!(',
              SRC+"GeneratedObjects.jl": b'function permissions(',
              "scripts/v22_generated_objects.py": b'class GeneratedObjectAudit:',
              "scripts/v22_reader_semantics.py": b'class ReaderSemantics:'}
EXPERIMENTS = {RUN: b'"search_experiment_version"=>(frozen ? 0 : 1)',
               SRC+"ExperimentSearch.jl": b'function before_use(',
               SRC+"ExperimentPayment.jl": b'function receipt!(',
               SRC+"OnlineDriver.jl": b'ExperimentSearch.prepare(',
               SRC+"OnlineSession.jl": b'ExperimentSearch.pay!(',
               SRC+"StepReview.jl": b'experiment=signature(record,"search_experiment")',
               "scripts/v22_search_experiments.py": b'class ExperimentReview:'}


@lru_cache(maxsize=32)
def experiments_supplied(commit):
    from scripts.v22_capabilities import snapshot
    files = snapshot(commit, EXPERIMENTS)
    present = [term in files.get(k, b"") for k, term in EXPERIMENTS.items()]
    require(not any(present) or all(present), "incomplete experimental producer")
    return all(present)


@lru_cache(maxsize=32)
def bound_competition(commit):
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ExperimentSearch.jl": b"proposal_inventory=copy(commands)",
            SRC+"ExperimentPayment.jl": b"function competition_stamp(",
            SRC+"OnlineSession.jl": b"ExperimentSearch.supplement_proof(record)",
            "scripts/v22_search_experiments.py": b"def proposal_commands("}
    files = snapshot(commit,tags)
    present = [marker in files.get(name,b"") for name,marker in tags.items()]
    require(not any(present) or all(present),"incomplete pre-arbitration binding")
    return all(present)


@lru_cache(maxsize=32)
def waiting_supplied(commit):
    """Only the signed producer can select the pending-input protocol."""
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ExperimentSearch.jl": b"function resume_input!(",
            SRC+"ExperimentPayment.jl": b"function settle_prerequisites!(",
            "scripts/v22_search_experiments.py": b"def resumed_input("}
    files = snapshot(commit, tags)
    present = [marker in files.get(name, b"") for name, marker in tags.items()]
    require(not any(present) or all(present), "incomplete missing-input protocol")
    return all(present)


@lru_cache(maxsize=32)
def search_companions(commit):
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ActionAgenda.jl": b'Invalid passive search observation',
            SRC+"ExperimentPayment.jl": b'function passive_search(order)',
            SRC+"OnlineDriver.jl": b'arbitration.ready,arbitration.ranking_ready,',
            "scripts/v22_search_experiments.py": b'def passive_search(order, arb):'}
    files = snapshot(commit, tags)
    present = [term in files.get(p, b"") for p, term in tags.items()]
    require(not any(present) or all(present), "incomplete passive search contract")
    return all(present)


@lru_cache(maxsize=32)
def revision_inputs(commit):
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"QuestionContracts.jl": b'function companion_revision(',
            SRC+"OnlineDriver.jl": b'TddESCat.freeze_question_prediction!(prediction.payload,c)',
            SRC+"UnsentDecisions.jl": b'function revision_rights(',
            SRC+"ActionAuthority.jl": b'authority_read_version(c,v)=',
            "scripts/v22_authority.py": b'def revision_sources('}
    files = snapshot(commit, tags)
    present = [term in files.get(p, b"") for p, term in tags.items()]
    require(not any(present) or all(present), "incomplete companion repair contract")
    return all(present)


@lru_cache(maxsize=32)
def search_readers(commit):
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ExperimentReaders.jl": b'function extra_predictions(',
            SRC+"ExperimentSearch.jl": b'record_readers!(readers,',
            SRC+"ExperimentPayment.jl": b'predictions=observed_predictions(',
            SRC+"OnlineDriver.jl": b'readers=search_readers[]',
            "scripts/v22_experiment_readers.py": b'def check_forecast(',
            "scripts/v22_search_experiments.py": b'ext.check_forecast('}
    files = snapshot(commit, tags)
    present = [term in files.get(p, b"") for p, term in tags.items()]
    require(not any(present) or all(present), "incomplete selected command readers")
    return all(present)


@lru_cache(maxsize=32)
def reachability_supplied(commit):
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ExperimentReach.jl": b"function reach_proof(",
            SRC+"ExperimentSearch.jl": b"cause=motivation(",
            SRC+"ExperimentReaders.jl": b"cause=motivation(",
            "scripts/v22_search_reach.py": b"class Basis:",
            "scripts/v22_search_experiments.py": b"scope=reach.Scope("}
    files = snapshot(commit, tags)
    matches = [tag in files.get(path, b"") for path, tag in tags.items()]
    require(all(matches) or not any(matches), "partial search reachability contract")
    return all(matches)


def composition_supplied(commit):
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ExperimentComposition.jl": b"function recursive_rows(",
            SRC+"ExperimentSearch.jl": b"record_gap!(readers,",
            SRC+"ExperimentPayment.jl": b"recursive=compose_predictions(",
            SRC+"OnlineDriver.jl": b'readers=search_readers[],forecast=decision_record["adjacent_effect"].forecast',
            "scripts/v22_experiment_composition.py": b"def reproduce(",
            "scripts/v22_search_experiments.py": b"recursive = comp.commitment("}
    files = snapshot(commit, tags)
    matches = [tag in files.get(path, b"") for path, tag in tags.items()]
    require(all(matches) or not any(matches), "partial recursive composition contract")
    return all(matches)


@lru_cache(maxsize=32)
def discrimination_supplied(commit):
    """The frozen producer, never its submitted scores, selects the comparison protocol."""
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ExperimentDiscrimination.jl": b"function dominated_by(",
            SRC+"ExperimentSearch.jl": b"selection=discriminate(",
            SRC+"ExperimentPayment.jl": b"trial_decision(use.ports,",
            SRC+"ExperimentReach.jl": b"verdict=extension_decision(",
            "scripts/v22_experiment_discrimination.py": b"def dominated_by(",
            "scripts/v22_search_experiments.py": b"stamp = contrasts.discriminate("}
    revisits = {SRC+"ExperimentPreparations.jl": b"function revisit_preparation(",
                SRC+"ExperimentSearch.jl": b"selection=revisit_preparation(",
                SRC+"ExperimentPayment.jl": b"preparation=preparation_failure(",
                SRC+"OnlineSession.jl": b'route=decision_record["generated_route"],generated)',
                "scripts/v22_experiment_discrimination.py": b"def revisit_preparation(",
                "scripts/v22_search_experiments.py": b"stamp = contrasts.revisit_preparation("}
    files = snapshot(commit, tags.keys() | revisits.keys())
    matches = [tag in files.get(path, b"") for path, tag in tags.items()]
    newer = [tag in files.get(path, b"") for path, tag in revisits.items()]
    require(all(matches) or not any(matches), "partial experiment discrimination contract")
    require(not any(newer) or all(matches) and all(newer), "partial preparation revisit contract")
    return 2 if all(newer) else all(matches)


def extensions_supplied(commit):
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ExperimentReach.jl": b"function image_guard(",
            SRC+"ExperimentSearch.jl": b"push!(frontier.extensions,",
            SRC+"ExperimentPayment.jl": b"extensions=observe_extensions(",
            "scripts/v22_search_reach.py": b"def observe_extensions(",
            "scripts/v22_search_experiments.py": b"reach.observe_extensions("}
    files = snapshot(commit, tags)
    matches = [tag in files.get(path, b"") for path, tag in tags.items()]
    require(all(matches) or not any(matches), "partial image guard contract")
    return all(matches)


def definitions_supplied(commit):
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ExperimentComposition.jl": b"components=discover_definitions(",
            SRC+"ExperimentDefinitions.jl": b"function proof_rows(",
            SRC+"FiniteCapabilities.jl": b'include("ImageDefinitions.jl")',
            SRC+"ImageDefinitions.jl": b"function guarded_definition(",
            "scripts/v22_experiment_composition.py": b"factors.rebuild(",
            "scripts/v22_experiment_definitions.py": b"def temporal("}
    files = snapshot(commit, tags)
    matches = [tag in files.get(path, b"") for path, tag in tags.items()]
    require(all(matches) or not any(matches), "partial finite definitions contract")
    return all(matches)


@lru_cache(maxsize=32)
def applications_supplied(commit):
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ExperimentComposition.jl": b"application=forecast_definition(",
            SRC+"ExperimentPayment.jl": b"update_applications!(updates,book,order,paid,",
            SRC+"ExperimentApplications.jl": b"function apply_definition(",
            "scripts/v22_experiment_composition.py": b"consumer.forecast(",
            "scripts/v22_experiment_applications.py": b"def rebind(",
            "scripts/v22_application_evidence.py": b"class ApplicationHistory:",
            "scripts/v22_growth_evidence.py": b"self.applications.record(",
            "scripts/v22_search_experiments.py": b"consumer.retain("}
    files = snapshot(commit, tags)
    matches = [tag in files.get(path, b"") for path, tag in tags.items()]
    require(all(matches) or not any(matches), "partial finite application contract")
    return all(matches)


@lru_cache(maxsize=32)
def products_supplied(commit):
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ExperimentComposition.jl": b"products=product_definitions!(",
            SRC+"ExperimentProducts.jl": b"function supported_product(",
            SRC+"ExperimentApplications.jl": b"observed=parameter_keys(",
            "scripts/v22_experiment_composition.py": b"product.problem(",
            "scripts/v22_experiment_products.py": b"def rebind(",
            "scripts/v22_experiment_applications.py": b"product.rebind("}
    files = snapshot(commit, tags)
    matches = [tag in files.get(path, b"") for path, tag in tags.items()]
    require(all(matches) or not any(matches), "partial joint read contract")
    return all(matches)


@lru_cache(maxsize=32)
def challenges_supplied(commit):
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ExperimentComposition.jl": b"challenge=competing_images!(",
            SRC+"ExperimentChallenges.jl": b"function intervention_plans(",
            "scripts/v22_experiment_challenges.py": b"def interventions(",
            "scripts/v22_experiment_composition.py": b"challenge.solve("}
    files = snapshot(commit, tags)
    matches = [tag in files.get(path, b"") for path, tag in tags.items()]
    require(all(matches) or not any(matches), "partial contrastive image contract")
    return all(matches)


@lru_cache(maxsize=32)
def scopes_supplied(commit):
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ExperimentComposition.jl": b"scope=scoped_trial!(",
            SRC+"ExperimentScope.jl": b"function scope_basis(",
            "scripts/v22_experiment_scope.py": b"def restrict(",
            "scripts/v22_experiment_composition.py": b"scoped.restrict("}
    files = snapshot(commit, tags)
    matches = [tag in files.get(path, b"") for path, tag in tags.items()]
    require(all(matches) or not any(matches), "partial source projection contract")
    return all(matches)


@lru_cache(maxsize=32)
def placement_supplied(commit):
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ExperimentPlacements.jl": b"function placement_search(",
            SRC+"PlacementImages.jl": b"function position_fibre(",
            SRC+"ExperimentPayment.jl": b"placements=place_predictions(",
            SRC+"ExperimentComposition.jl": b"return placement_search(",
            "scripts/v22_experiment_placements.py": b"def permission(",
            "scripts/v22_placement_images.py": b"def program(",
            "scripts/v22_placement_evidence.py": b"class PlacementHistory:",
            "scripts/v22_search_experiments.py": b"placement.commitment("}
    files = snapshot(commit, tags)
    matches = [tag in files.get(path, b"") for path, tag in tags.items()]
    require(all(matches) or not any(matches), "partial relative placement contract")
    conditional = {SRC+"PlacementContexts.jl": b"function repair_position(",
                   SRC+"ExperimentPlacements.jl": b"version=2,control=false",
                   "scripts/v22_placement_contexts.py": b"def context(",
                   "scripts/v22_placement_images.py": b"conditions.proof(",
                   "scripts/v22_placement_evidence.py": b"def conditional_counts("}
    more = snapshot(commit, conditional)
    extra = [tag in more.get(path, b"") for path, tag in conditional.items()]
    continuation = {SRC+"ExperimentPlacements.jl": b"version=3,control=false",
                    SRC+"PlacementImages.jl": b"complete_arrivals!(",
                    SRC+"ArrivalSuccessors.jl": b"function invoke_successor(",
                    "scripts/v22_arrival_successors.py": b"def compile_program(",
                    "scripts/v22_experiment_placements.py": b"images.successor.invoke(",
                    "scripts/v22_placement_evidence.py": b"unproved arrival schedule"}
    data = snapshot(commit, continuation)
    started = [tag in data.get(path, b"") for path, tag in continuation.items()]
    current = SRC+"ExperimentPlacements.jl"
    focused = {current: b"version=4,control=false",
               SRC+"PlacementImages.jl": b"budget[]-=length(frames)*length(colours)",
               SRC+"ArrivalSuccessors.jl": b"wanted[pair]=g.history[pair]",
               "scripts/v22_arrival_successors.py": b"needed[pair] = history[pair]",
               "scripts/v22_experiment_placements.py": b"focused=version >= 4",
               "scripts/v22_placement_images.py": b"if len(active) == count:",
               "scripts/v22_placement_evidence.py": b'in (3, 4) and hits'}
    projection = snapshot(commit, focused)
    narrowed = [tag in projection.get(path, b"") for path, tag in focused.items()]
    rivals = {current: b"version=5,control=false",
              SRC+"ArrivalSuccessors.jl": b"function timing_test(",
              SRC+"PlacementImages.jl": b"function timing_masks(",
              "scripts/v22_arrival_successors.py": b"def timing_test(",
              "scripts/v22_experiment_placements.py": b"timing=version >= 5",
              "scripts/v22_placement_images.py": b"successor.timing_test(",
              "scripts/v22_placement_evidence.py": b'in (3, 4, 5) and hits'}
    timing = snapshot(commit, rivals)
    temporal = [tag in timing.get(path, b"") for path, tag in rivals.items()]
    contacts = {current: b"version=6,control=false",
                SRC+"ContactImages.jl": b"function invoke_contact(",
                SRC+"ExperimentSearch.jl": b'include("ContactImages.jl")',
                SRC+"ArrivalSuccessors.jl": b'c.state=="contact"',
                SRC+"PlacementImages.jl": b"complete_contacts!(",
                "scripts/v22_contact_images.py": b"def preimages(",
                "scripts/v22_placement_images.py": b"contact.extend(",
                "scripts/v22_experiment_placements.py": b"images.contact.invoke(",
                "scripts/v22_placement_evidence.py": b"unproved contact image"}
    image = snapshot(commit, contacts)
    linked = [tag in image.get(path, b"") for path, tag in contacts.items()]
    indexed = {current: b"version=7,control=false",
               SRC+"IncidenceDeletions.jl": b"function excess_witness(",
               SRC+"ExperimentSearch.jl": b'include("IncidenceDeletions.jl")',
               SRC+"PlacementImages.jl": b"retained_offsets(",
               SRC+"ContactImages.jl": b"function incidence_component(",
               "scripts/v22_incidence_deletions.py": b"def overpredicts(",
               "scripts/v22_experiment_placements.py": b"indexed=version >= 7",
               "scripts/v22_placement_images.py": b"projection.relevant(",
               "scripts/v22_placement_evidence.py": b'in (3, 4, 5, 6, 7) and hits'}
    folded = snapshot(commit, indexed)
    shares = [tag in folded.get(path, b"") for path, tag in indexed.items()]
    partitions = {current: b"version=11,control=false",
                  SRC+"EffectCompletion.jl": b"issubset(claim.omitted,protected)",
                  "scripts/v22_experiment_placements.py": b"def placement_obligation(",
                  "scripts/v22_placement_evidence.py": b"altered pre-filter domain",
                  "scripts/v22_effect_completion.py": b"not set(claim[\"omitted\"]) <= set(protected)"}
    complete = snapshot(commit, partitions)
    domains = [tag in complete.get(path, b"") for path, tag in partitions.items()]
    if any(domains):
        require(all(domains) and b"obligation=placement_obligation(" in complete[current]
                and b"version=10,control=false" not in complete[current], "partial strict extension")
    challenge = {current: partitions[current] if all(domains) else b"version=10,control=false",
                 SRC+"EffectCompletion.jl": b"ExperimentSearch.promote_replacement(",
                 "scripts/v22_experiment_placements.py": b"def endpoint_contrast(",
                 "scripts/v22_placement_evidence.py": b"unearned endpoint replacement",
                 "scripts/v22_effect_completion.py": b"or promote_replacement(order, p)"}
    vote = snapshot(commit, challenge)
    promotions = [tag in vote.get(path, b"") for path, tag in challenge.items()]
    if any(promotions):
        require(all(promotions) and b"version=9,control=false" not in vote[current]
                and b"contrast=endpoint_contrast(" in vote[current]
                and b"p.path==\"reuse\" && !promote_replacement(" in vote[current]
                and b"not promote_replacement(order, p)" in vote["scripts/v22_experiment_placements.py"]
                and b"detached replacement authority" in vote["scripts/v22_placement_evidence.py"],
                "partial endpoint challenge")
    inverse = {current: challenge[current] if all(promotions) else b"version=9,control=false",
               SRC+"ReciprocalImages.jl": b"function complete_reciprocals!(",
               SRC+"PlacementImages.jl": b"complete_reciprocals!(",
               "scripts/v22_reciprocal_images.py": b"def extend(",
               "scripts/v22_placement_images.py": b"reciprocal.extend(",
               "scripts/v22_experiment_placements.py": b"invert=version >= 9",
               "scripts/v22_placement_evidence.py": b'unsupported reciprocal image'}
    trial = snapshot(commit, inverse)
    inverses = [tag in trial.get(path, b"") for path, tag in inverse.items()]
    if any(inverses):
        require(all(inverses) and b"version=8,control=false" not in trial[current], "partial reciprocal binding")
    separated = {current: inverse[current] if all(inverses) else b"version=8,control=false",
                 SRC+"EffectCompletion.jl": b"ExperimentSearch.placement_permitted(",
                 "scripts/v22_experiment_placements.py": b"def placement_trigger(",
                 "scripts/v22_placement_evidence.py": b"def placement_drives(",
                 "scripts/v22_effect_completion.py": b'placement_permitted(order["mode"], issue)'}
    sources = snapshot(commit, separated)
    split = [tag in sources.get(path, b"") for path, tag in separated.items()]
    if any(split):
        require(all(split) and not linked[0] and all(linked[1:]) and
                not shares[0] and not shares[-1] and all(shares[1:-1]) and
                b"masked=masked_trigger(Symbol(plan.mode),trigger)" in sources[current] and
                b"repair=version >= 8 or pool.mode" in sources["scripts/v22_experiment_placements.py"] and
                (b"in (3, 4, 5, 6, 7, 8, 9, 10, 11) and hits" if all(domains) else
                 b"in (3, 4, 5, 6, 7, 8, 9, 10) and hits" if all(promotions) else
                 b"in (3, 4, 5, 6, 7, 8, 9) and hits" if all(inverses) else
                 b"in (3, 4, 5, 6, 7, 8) and hits") in sources["scripts/v22_placement_evidence.py"],
                "partial placement driver separation")
    elif any(shares):
        require(all(shares) and not linked[0] and all(linked[1:]), "partial incidence projection")
    if any(started) or any(narrowed) or any(temporal) or any(linked):
        require(all(matches) and conditional[current] not in more.get(current, b"") and
                all(tag in more.get(path, b"") for path, tag in conditional.items() if path != current) and
                all(tag in data.get(path, b"") for path, tag in continuation.items() if path != current),
                "partial arrival successor contract")
        if any(temporal) or any(linked):
            ready = all(temporal)
            if any(linked):
                require((all(linked) or all(shares) or all(split)) and rivals[current] not in timing.get(current, b"") and
                        rivals["scripts/v22_placement_evidence.py"] not in timing.get(
                            "scripts/v22_placement_evidence.py", b""), "partial contact image")
                ready = all(tag in timing.get(path, b"") for path, tag in rivals.items()
                            if path not in (current, "scripts/v22_placement_evidence.py"))
            require(ready and continuation[current] not in data.get(current, b"") and
                    focused[current] not in projection.get(current, b"") and
                    all(tag in projection.get(path, b"") for path, tag in focused.items()
                        if path not in (current, "scripts/v22_placement_evidence.py")),
                    "partial arrival timing contrast")
            if all(promotions):
                return 11 if all(domains) else 10
            return 9 if all(inverses) else 8 if all(split) else 7 if all(shares) else 6 if any(linked) else 5
        if any(narrowed):
            require(all(narrowed) and continuation[current] not in data.get(current, b""),
                    "partial placement deletion projection")
            return 4
        require(all(started), "missing successor version")
        return 3
    require(not any(extra) or (all(matches) and all(extra)), "partial placement conditions")
    return 2 if all(extra) else int(all(matches))


@lru_cache(maxsize=32)
def transport_supplied(commit):
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ExperimentTransport.jl": b"function transport_row!(",
            SRC+"ExperimentComposition.jl": b"transport=transport_row!(",
            SRC+"ExperimentApplications.jl": b"retain_transport!(",
            "scripts/v22_experiment_transport.py": b"def projections(",
            "scripts/v22_experiment_composition.py": b"roles.forecast(",
            "scripts/v22_experiment_applications.py": b"roles.retain(",
            "scripts/v22_search_experiments.py": b"transport=self.transport"}
    files = snapshot(commit, tags)
    matches = [tag in files.get(path, b"") for path, tag in tags.items()]
    require(all(matches) or not any(matches), "partial command transport contract")
    return all(matches)


@lru_cache(maxsize=32)
def trial_reuse_supplied(commit):
    from scripts.v22_capabilities import snapshot
    tags = {SRC+"ExperimentApplications.jl": b"function tested_grant(",
            SRC+"ExperimentTrialDomains.jl": b"function fibre_guard(",
            "scripts/v22_trial_domains.py": b"def minimal_union(",
            "scripts/v22_experiment_applications.py": b"def next_grant(",
            "scripts/v22_experiment_composition.py": b"trial_reuse=trial_reuse",
            "scripts/v22_search_experiments.py": b"trial_reuse=self.trial_reuse"}
    files = snapshot(commit, tags)
    matches = [tag in files.get(path, b"") for path, tag in tags.items()]
    require(all(matches) or not any(matches), "partial trial consumption contract")
    return all(matches)


def experiment_declaration(commit, record, frozen=False):
    from scripts.v22_search_experiments import MODES
    if not experiments_supplied(commit):
        require("search_experiment_version" not in record and "search_experiment_mode" not in record,
                "unsolicited search experiment")
        return None
    mode = record.get("search_experiment_mode")
    version = record.get("search_experiment_version")
    require(type(version) is int and version == int(not frozen)
            and (mode == "disabled" if frozen else mode in MODES)
            and (frozen or mode == record.get("unified_search_mode", mode)), "changed experimental search permission")
    return None if frozen else mode


def from_files(files):
    if not any(term in files.get(k, b"") for k, term in ROUTES.items()):
        return False
    require(all(term in files.get(k, b"") for k, term in {**ROUTES, **COMPONENTS}.items()),
            "incomplete step producer")
    return True


@lru_cache(maxsize=32)
def supplied(commit):
    from scripts.v22_capabilities import snapshot
    return from_files(snapshot(commit, {**ROUTES, **COMPONENTS}))


def declaration(commit, record, frozen=False):
    value = record.get("step_review_version")
    if supplied(commit):
        require(type(value) is int and value == int(not frozen), "wrong step protocol")
    else:
        require("step_review_version" not in record, "unsolicited step protocol")


@lru_cache(maxsize=64)
def issued_operations(commit):
    from scripts.v22_capabilities import snapshot
    from scripts.v22_protocol import parse
    path = "gap/ActionCognition/protocol.tsv"
    spec = parse(snapshot(commit, (path,))[path].decode())
    return spec.version, spec.operations


def configure(ledger, commit, *, session=None, build=None):
    from scripts.v22_effect_completion import supplied as effect_completion_supplied
    from scripts.v22_factor_uses import supplied as factor_supplied
    from scripts.v22_recursive_trials import supplied as whole_supplied
    from scripts.v22_revision_trials import supplied as revision_supplied
    ledger.directed = (session or {}).get("reverse_experiment")
    ledger.revision_inputs = revision_inputs(commit)
    ledger.step_review = supplied(commit) and ledger.method_protocol != 0
    if ledger.step_review:
        from scripts.v22_generated_objects import GeneratedObjectAudit
        from scripts.v22_reader_semantics import ReaderSemantics
        require(ledger.method_protocol == 8, "wrong method protocol for reviewed step")
        ledger.generated_reads.semantics = ReaderSemantics()
        ledger.objects = GeneratedObjectAudit()
    if session is not None:
        if session.get("common_action_version") == 57 and "unified_search_version" in session:
            native = session.get("native_action_category")
            protocol, operations = issued_operations(commit)
            require(isinstance(native, dict) and native.get("protocol") == protocol
                    and native.get("operations") == list(operations), "native operations changed since issue")
        mode = experiment_declaration(commit, session, session["frozen"])
        if ledger.directed is not None:
            from scripts.v22_directed_receipts import configuration
            require(mode == "full" and ledger.step_review, "directed vote without full step protocol")
            configuration(ledger.directed)
        if mode is not None:
            from scripts.v22_search_experiments import ExperimentReview
            require(ledger.step_review and build, "experiment without reviewed build")
            ledger.route_review.experiments = ExperimentReview(mode, build, bound_competition=bound_competition(commit),
                                                               waiting_protocol=waiting_supplied(commit),
                                                               companions=search_companions(commit),
                                                               discrimination=discrimination_supplied(commit),
                                                               readers=search_readers(commit),
                                                               reachability=reachability_supplied(commit),
                                                               composition=composition_supplied(commit),
                                                               extensions=extensions_supplied(commit),
                                                               definitions=definitions_supplied(commit),
                                                               applications=applications_supplied(commit),
                                                               products=products_supplied(commit),
                                                               challenges=challenges_supplied(commit),
                                                               scopes=scopes_supplied(commit),
                                                               trial_reuse=trial_reuse_supplied(commit),
                                                               transport=transport_supplied(commit),
                                                               fill_effects=effect_completion_supplied(commit),
                                                               factor_protocol=factor_supplied(commit),
                                                               whole_protocol=whole_supplied(commit),
                                                               revision_protocol=revision_supplied(commit),
                                                               placements=placement_supplied(commit))


def verify(enabled, event, decision, check, prior, ordinal, previous, *, experiments=False, repairs=False,
           factors=False, directed=None, response=None):
    if enabled is None:
        return None
    from scripts.v22_authority import revision_sources
    revision_sources(decision, expected=repairs)
    if not repairs:
        require(not any(r["cause"]["reason"] == "revision_input" for r in decision.get("unsent_revisions", ())),
                "unsolicited companion withdrawal")
    for section in (decision, check):
        require(("search_experiment_version" in section) == experiments and
                (not experiments or enabled and type(section["search_experiment_version"]) is int and
                 section["search_experiment_version"] == 1), "missing or unsolicited experimental protocol")
        require(experiments or "search_experiment" not in section, "unauthorized experiment")
        require(factors or "factor_uses" not in section, "unauthorized factor use")
        require(directed is not None or "reverse_experiment" not in section, "undeclared directed experiment")
        require(("step_review" in section) == enabled and ("step_review_version" in section) == enabled,
                "missing or unsolicited step review")
        if enabled:
            v = section["step_review_version"]
            require(type(v) is int and v == 1, "wrong step version")
        else:
            require("generated_objects" not in section, "objects outside step protocol")
    require(("step_followup" in check) == enabled, "missing or unsolicited follow-up")
    if not enabled:
        return None
    order, paid, follow = decision["step_review"], check["step_review"], check["step_followup"]
    frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
    command = list(action(event["action"]))
    isolated = "isolated_probe" in decision
    read = not isolated and 1 <= command[0] <= 6
    from scripts.v22_directed_receipts import verify as verify_directed
    verify_directed(directed, event, decision, check, prior, response, read=read)
    require(("factors" in order) == factors and
            ("factor_uses" in decision) == ("factor_uses" in check) == (factors and read) and
            (not factors or order["factors"] == (decision["factor_uses"]["seal"] if read else None)),
            "incomplete or unbound factor plan")
    require(("experiment" in order) == experiments and
            ("search_experiment" in decision) == ("search_experiment" in check) == (experiments and read) and
            (not experiments or order["experiment"] == (decision["search_experiment"]["seal"] if read else None)),
            "incomplete or unbound experimental record")
    scope = dict(before=event["before_ref"], sequence=event["sequence"], command=command,
                 isolated=isolated, methods=not isolated, read=read, route=read, extent=list(frame.shape),
                 image=sha256(frame.tobytes(order="F")).hexdigest())
    require(command[0] in prior["available_actions"] and decision["command_id"] == event["command_ref"]
            and decision["before_ref"] == scope["before"] and decision["action"] == event["action"]
            and prior["state"] == "NOT_FINISHED" and digest(scope) == digest(order["scope"])
            and all(type(v["version"]) is int and v["version"] == 1 for v in (order, paid, follow))
            and order["seal"] == digest({k: v for k, v in order.items() if k != "seal"})
            and paid["seal"] == order["seal"] and paid["event"] == event["event_id"],
            "detached step or changed menu")
    for key, name, due in (("capability", "capability", read), ("generated_reads", "reader", read),
                           ("generated_objects", "objects", read), ("generated_methods", "methods", not isolated)):
        require((key in decision) == due and (key in check) == due
                and order[name] == (decision[key]["seal"] if due else None), "incomplete step obligation")
    require(("generated_route" in decision) == read and ("generated_route" in check) == read
            and (order["route"] is not None) == read and (order["read"] is not None) == read
            and (paid["methods"] is not None) != isolated
            and all((paid[k] is not None) == read for k in ("route", "finite", "read")),
            "incomplete step settlement")
    window = follow["window"]
    require(follow["ordinal"] == ordinal and follow["event"] == event["event_id"]
            and follow["sequence"] == scope["sequence"] and follow["before"] == scope["before"]
            and follow["command"] == command and (previous is None or follow["previous"] == previous)
            and window["start"] == (ordinal-1)//5*5 + 1 and window["stop"] == ordinal
            and window["complete"] is (ordinal % 5 == 0), "noncontiguous step follow-up")
    return follow["seal"]
