"""Learn a competing read from co-observed public input and output roles.

Only the original arbiter can give a question service. A calculation with
the same command, or another prefix with equal pixels, is not a receipt.
"""
module ExperimentSearch
import ..TddESCat as T
const A=T.AdjacentEffects
const D=T.GeneratedReads
const G=T.GeneratedRoutes
const Command=G.Command
const VERSION=1
const HEAD="experiment-search/head"
const ROLE="experiment-search/use/"
const WAIT="experiment-search/wait/"
const MODES=(:full,:shadow,:no_failure,:no_opportunity,:no_discovery,:no_retention)

struct ExperimentEvent
    kind::Symbol
    origin::String
    data::NamedTuple
end

# The type signature, effect and visibility of a computation are in the
# catalogue. Neither a task name nor a descriptive label is a search key.
function catalog()
    address=A.ReadGraph(A.ReadPort(:command,:command))
    read=A.ReadGraph(A.ReadPort(:surface,:image),A.ReadPort(:input,:site))
    available=union(A.available_reads(address,:site),A.available_reads(read,:colour))
    rows=sort!([(String(k),String.(v.inputs),String(v.result),String(v.guard),v.symmetric)
         for (k,v) in A.ReadCatalog if k in available])
    T.semantic_hash((VERSION,rows))
end

function session(config,frozen;expected=nothing)
    if !haskey(config,"search_experiment_version")
        haskey(config,"search_experiment_mode") && error("Missing experimental version")
        return false
    end
    version=config["search_experiment_version"]
    version===(frozen ? 0 : VERSION) || error("Experimental search version changed")
    mode=get(config,"search_experiment_mode",nothing)
    mode==(frozen ? "disabled" : string(isnothing(expected) ? T.search_mode() : expected)) &&
        (frozen || mode==get(config,"unified_search_mode",mode)) &&
        (frozen || get(config,"step_review_version",nothing)===1 &&
            get(config,"source_route_version",nothing)===1 && mode in String.(MODES)) ||
        error("Experimental search needs the same reviewed voter")
    !frozen
end

function boundary(index,obs,prefix,remaining,build;mode=T.search_mode())
    build isa AbstractDict && (build=build["source_sha256"])
    owner=isdefined(T,:SEARCH_BUILD) ? T.SEARCH_BUILD[] : ""
    mode in MODES && !isempty(prefix) && remaining>0 && !isempty(build) &&
        (isempty(owner) || owner==build) && obs.state=="NOT_FINISHED" || error("Invalid experimental boundary")
    (;prefix,menu=sort!(unique(obs.available_actions)),protection=(;remaining,image=G.route_image(obs)),
      permissions=(;control=false,mode=string(mode)),build,catalog=catalog(),
      generation=index.generation)
end

# One representative per genuinely equal historical input column. A
# current click is a different expression and is evaluated at its own
# coordinates at each occurrence. Its address is never an output label.
function matching_inputs(history,blocks)
    rows=Dict{Int,Dict{Int,BitSet}}()
    function positions(i,value)
        index=get!(rows,i) do
            sample=history.samples[i]
            table=Dict{Int,BitSet}()
            for b in blocks
                k=first(b.sites)
                push!(get!(BitSet,table,D.ink(sample.frame,k)),k)
            end
            if first(sample.command)==6
                push!(get!(BitSet,table,G.at(sample.frame,sample.command[2:3]...)),0)
            end
            table
        end
        get(index,value,nothing)
    end
    prefix_intersections(positions)
end

# Each call to matching_inputs creates a fresh closure for exactly one frozen
# prefix. Its rows and their bit sets are immutable for the life of the plan.
# Never retain a site, a negative result or an ordering across a new prefix.
function prefix_intersections(positions; observed=nothing)
    failures=Dict{Tuple{Int,Int},Vector{Tuple{Int,Int}}}()
    reductions=Dict{Tuple{Int,Int},Tuple{Int,Int}}()
    function matches(indices,answers)
        length(indices)==length(answers) && !isempty(indices) ||
            throw(ArgumentError("Missing joint input rows"))
        requirements=Tuple{Int,Int}[(index,value) for (index,value) in zip(indices,answers)]
        # A proof for a subset rejects its supersets, including permutations.
        # Every key contains the sample and the demanded value.
        available=nothing
        for requirement in requirements
            proof=get(failures,requirement,nothing)
            isnothing(proof) && continue
            isnothing(available) && (available=Set(requirements))
            if all(item->item in available,proof)
                isnothing(observed) || observed(:reuse,copy(proof))
                return BitSet()
            end
        end
        terms=Tuple{Tuple{Int,Int},BitSet}[]
        for requirement in requirements
            column=positions(requirement...)
            if isnothing(column) || isempty(column)
                failures[requirement]=[requirement]
                isnothing(observed) || observed(:missing,[requirement])
                return BitSet()
            end
            push!(terms,(requirement,column))
        end
        # Use empirical rejection per inspected candidate only within this
        # immutable table. Size and then the input pair break score ties.
        function priority(term)
            removed,examined=get(reductions,first(term),(0,0))
            (-removed/(1+examined),length(last(term)),first(term))
        end
        sort!(terms;by=priority)
        selected=copy(last(first(terms)))
        support=Tuple{Int,Int}[first(first(terms))]
        for (requirement,column) in Iterators.drop(terms,1)
            count_before=length(selected)
            intersect!(selected,column)
            decrease=count_before-length(selected)
            removed,examined=get(reductions,requirement,(0,0))
            reductions[requirement]=(removed+decrease,examined+count_before)
            # An unchanged intersection contributes no premise to the proof.
            iszero(decrease) && continue
            push!(support,requirement)
            if isempty(selected)
                failures[requirement]=support
                isnothing(observed) || observed(:conflict,copy(support))
                return selected
            end
        end
        isnothing(observed) || observed(:complete,copy(support))
        selected
    end
    matches
end

# Reconstruct a complete, typed program only for the winning relation. The
# finite reverse index has removed non-solutions, but is not a proof. The
# interpreter must recover the relation from the original data independently.
function fit_program(d,choice,indices;recheck=false,transfer=false)
    slots=Symbol[Symbol(:input,i) for i in eachindex(choice.ports)]
    ports=[A.ReadPort(:surface,:image); [A.ReadPort(name,:site) for name in slots]]
    cmd=A.ReadGraph(A.ReadPort(:command,:command))
    binding=A.derive_reads!(cmd,:site)
    dynamic=0 in choice.ports
    dynamic && (!binding.complete || length(binding.result)!=1) && error("Unverified command projection")
    width=size(d.frame,2)
    function evidence(frame,c,before)
        values=Dict(:surface=>A.ReadDatum(frame,:before,before))
        for (name,k) in zip(slots,choice.ports)
            point=if k==0
                datum=Dict(:command=>A.ReadDatum(c,:before,before))
                actual=A.evaluate_read(cmd,only(binding.result),datum)
                actual.known && actual.value==c[2:3] || error("Unbound click input")
                actual.value
            else
                D.point(width,k)
            end
            values[name]=A.ReadDatum(point,:before,before)
        end
        values
    end
    examples=A.ReadExample[]
    for (i,v) in zip(indices,choice.answers)
        s=d.samples[i]
        push!(examples,A.ReadExample(s.event,evidence(s.frame,s.command,s.before),v))
    end
    ops=A.available_reads(A.ReadGraph(ports...),:colour)
    fit=A.synthesize_read(ports,:colour,examples;allowed=ops,depth=1)
    fit.status==:matched || error("Missing typed colour reader")
    now=evidence(d.frame,choice.command,d.before)
    result=A.predict_read(fit,now;witnesses=true)
    result.complete && result.reason in (:agreed,:split) &&
        Set(r.value for r in result.variants)==Set(choice.values) &&
        length(result.variants)==length(choice.ports) ||
        error("Read program differs from the finite relation")
    for r in result.variants
        r.reads==[d.before] && r.support==sort(choice.sources) &&
            all(e->A.evaluate_read(r.graph,r.root,e.values).value==e.answer,examples) ||
            error("Unverified prediction path")
    end
    # Conserve one vote per outcome, independent of how many expressions
    # produced it. The paths share sources, so no empirical weights exist.
    values=unique([choice.values;choice.reference])
    losses=[Int[a==b ? 0 : length(choice.sites) for a in values] for b in values]
    risk=G.information(values,losses)
    (risk.changes || recheck && length(values)==1) && risk.groups==length(values) && isnothing(risk.gain) ||
        error("Unobservable experiment or unearned probability")
    checked=(;nodes=fit.operations,executions=fit.executions,distinct=risk.groups,weighted=false,
        complete=result.complete,operations=String.(ops),
        projection=dynamic ? string(first(only(cmd.ops))) : nothing)
    transfer || return checked
    # Store only a verified slice. Its arguments will be rebound to the
    # confirmed address at settlement, never to a response cell.
    operation,inputs=only(first(result.variants).graph.ops)
    all(r->length(r.graph.ports)==2 && r.root==3 && only(r.graph.ops)==(operation,inputs),
        result.variants) || error("Incompatible prediction programs")
    program=(;operation=string(operation),inputs,checked.projection)
    (;checked...,program,prefix=0)
end

# Unseen commands share the older table only when equality with every
# observed whole command gives the same answer. A new command projection
# additionally reads the button and its current addressed pixel.
function representatives(history,commands,obs)
    seen=Set(s.command for s in history.samples)
    used=Set{Command}()
    out=Command[]
    for c in unique(commands)
        G.admissible(c,obs) || continue
        key=c in seen ? c : (first(c),-2,first(c)==6 ? G.at(history.frame,c[2:3]...) : -1)
        key in used && continue
        push!(used,key)
        push!(out,c)
    end
    out
end

function ready_input(d,ports,c,accepted)
    values=Int[]
    inputs=Int[]
    selected=BitSet()
    for k in (isnothing(accepted) ? ports : Iterators.flatten(((accepted,),ports)))
        val=k==0 ? G.at(d.frame,c[2:3]...) : D.ink(d.frame,k)
        val in selected && continue
        push!(selected,val)
        push!(values,val)
        push!(inputs,k)
    end
    (;ports=inputs,values)
end

# A missing input grants no vote and cannot affect the ranking. Reopening
# requires the same role, action class and prior, and a port which fits the
# entire (now longer) prefix. An old static column or click that already
# failed cannot start fitting by appending rows. Only a newly visible
# column can do so. Recover its first net edit from the confirmed prefix.
function resume_input!(resumed,activated,d,book,problem,ports,sources)
    previous=get(book.stats,WAIT*problem,nothing)
    isnothing(previous) && return
    input=first(ports)
    slot=previous.slot
    input>0 && slot in eachindex(d.samples) &&
        d.samples[slot].event==previous.event && d.samples[slot].before==previous.before ||
        error("Detached missing-input receipt")
    start=get!(activated,input) do
        something(findfirst(s->haskey(s.writes,input),d.samples),0)
    end
    start>=slot || error("Projection was already visible at the missing-input prefix")
    push!(resumed,(;problem,previous,input,appeared=d.samples[start].event,
                    source=first(sources),support=length(sources)))
end

include("ExperimentReach.jl")
include("ExperimentReaders.jl")
include("ExperimentComposition.jl")
include("ExperimentDefinitions.jl")
include("ExperimentApplications.jl")
include("ExperimentProducts.jl")
include("ExperimentChallenges.jl")
include("ExperimentScope.jl")
include("ExperimentTrialDomains.jl")
include("ExperimentTransport.jl")
include("PlacementContexts.jl")
include("ArrivalSuccessors.jl")
include("ContactImages.jl")
include("ReciprocalImages.jl")
include("IncidenceDeletions.jl")
include("PlacementImages.jl")
include("ExperimentPlacements.jl")
include("ExperimentDiscrimination.jl")
include("ExperimentPreparations.jl")

function discover(d,book,obs,commands,forecasts,route,remaining,mode,invalid;readers=nothing,groups=nothing)
    active=representatives(d,commands,obs)
    supplied=Dict(t.command=>t.effects for t in forecasts)
    isnothing(readers) || merge!(readers.tables,supplied)
    isempty(setdiff(active,keys(supplied))) || error("Experiment lost a complete command")
    blocks=[b for b in d.groups if !all(iszero,b.answers)]
    matches=matching_inputs(d,blocks)
    lookup=IdDict{Any,Dict{Int,Int}}()
    function reference(c,site,prior)
        table=supplied[c]
        values=get!(lookup,table) do
            Dict(D.site(size(d.frame,2),first(e.members)...)=>e.value for e in table if e.phase==0)
        end
        get(values,site,prior)
    end
    unresolved=nothing
    reach=reach_index(d,book,blocks,matches,mode,groups)
    activated=Dict{Int,Int}()
    candidates=NamedTuple[]
    permissions=Dict{Command,String}()
    held=held_inputs(size(d.frame,2),route.offer)
    failures=opportunities=explorations=joint=attempted=matched=masked=aliases=waiting=0
    ready=remaining>1 && isempty(intersect(Set(D.source_ids(d)),invalid))
    frontier=(;pending=NamedTuple[],resumed=NamedTuple[],transitions=NamedTuple[],extensions=NamedTuple[],
               eligible=ready ? sort!(D.code.(active)) : Int[])
    bybutton=Dict{Int,Vector{Int}}()
    for (i,s) in pairs(d.samples)
        push!(get!(Vector{Int},bybutton,first(s.command)),i)
    end
    buttons=unique(first.(active))
    for b in blocks
        ready || break
        k=first(b.sites)
        prior=D.ink(d.frame,k)
        protected=!isdisjoint(held,b.sites)
        all(i->D.ink(d.frame,i)==prior,b.sites) || error("Different inputs in one effect role")
        for button in buttons
            haskey(bybutton,button) || continue
            indices=[i for i in bybutton[button] if D.ink(d.samples[i].frame,k)==prior]
            any(i->!iszero(b.answers[i]),indices) || continue
            answers=[D.paint(b.answers[i],prior) for i in indices]
            sources=[d.samples[i].event for i in indices]
            diff=findfirst(!=(first(answers)),answers)
            conflict=isnothing(diff) ? String[] : [first(sources),sources[diff]]
            # The original role and its diagonal are fixed before consulting
            # the software catalogue or the available candidate addresses.
            problem=T.semantic_hash((d.anchor,button,b.sites,prior,0))
            attempted+=1
            ports=matches(indices,answers)
            if isempty(ports)
                waiting+=1
                if !isnothing(diff)
                    failures+=1
                    record_gap!(readers,problem,indices,answers,b.sites,prior,conflict,mode)
                    isnothing(unresolved) && (unresolved=(;problem,conflict,reason="no_matching_input",
                        wake="new_projection_or_role_split"))
                end
                push!(frontier.pending,(;problem,button,site=k,members=length(b.sites),prior,
                                         source=first(sources),support=length(sources)))
                continue
            end
            matched+=1
            basis=(;index=reach,b.sites,prior,indices,answers,ports,by_slot=Dict{Int,NamedTuple}())
            record_readers!(readers,problem,indices,ports,answers,sources,b.sites,prior,conflict,mode,basis)
            mode in (:shadow,:no_discovery,:no_retention) ||
                resume_input!(frontier.resumed,activated,d,book,problem,ports,sources)
            old=mode==:no_retention ? nothing : get(book.stats,ROLE*problem,nothing)
            qualifies=!isnothing(old) && old.status=="retained" && !isnothing(old.port) && old.port in ports && old.event in sources
            accepted=qualifies ? old.port : nothing
            for c in active
                first(c)==button || continue
                candidate=projection_input(d,ports,c,accepted)
                baseline=reference(c,k,prior)
                cause=motivation(d,c,basis,ports,conflict,mode,problem;candidate.emissions)
                if !isnothing(cause.test)
                    push!(frontier.extensions,(;problem,command=c,site=k,b.sites,prior,sources,
                                               reference=baseline,cause.test...))
                end
                distinct=length(candidate.values)!=1 || only(candidate.values)!=baseline
                if cause.reach.kind in ("new_domain","new_result","decidable")
                    push!(frontier.transitions,(;problem,command=c,failed=!isempty(conflict),distinct,cause.reach))
                end
                distinct || continue
                failures+=cause.trigger=="failure"
                opportunities+=cause.trigger=="opportunity"
                explorations+=cause.trigger=="exploration"
                joint+=!isempty(conflict) && cause.reach.kind in ("new_domain","new_result","decidable")
                if masked_trigger(mode,cause.trigger)
                    masked+=1
                    continue
                end
                p=route.offer
                if !isnothing(p) && p.kind=="experiment" && p.command==c && p.effect.phase==0 &&
                        p.effect.members==D.point.(size(d.frame,2),b.sites) &&
                        issubset(candidate.values,p.trial.answers)
                    aliases+=1
                    continue
                end
                permission=get!(permissions,c) do
                    protection(d,c,p,supplied[c])
                end
                permission=="clear" || continue
                if protected
                    # At least one of the competing values changes a held
                    # cell. This rules out active requests on this command,
                    # including a different request considered earlier.
                    permissions[c]="at_risk"
                    continue
                end
                previous=old
                fallback=isnothing(old) ? nothing : candidate.cold
                path=if qualifies
                    "reuse"
                elseif !isnothing(old)
                    "reproof"
                else
                    "new"
                end
                vote=(;problem,cause...,conflict,command=c,prior,sites=b.sites,phase=0,sources,answers,
                    candidate.ports,candidate.values,reference=baseline,path,previous,fallback)
                push!(candidates,(;vote,indices,inputs=ports,candidate.work))
            end
        end
    end
    blocked=[(;command=D.code(c),reason=permissions[c]) for c in active if get(permissions,c,"clear")!="clear"]
    isempty(blocked) || filter!(r->permissions[r.vote.command]=="clear",candidates)
    selection=discriminate(active,candidates,frontier.extensions,groups)
    if !isnothing(readers)
        selection=revisit_preparation(selection,candidates,reach,active,route.offer,invalid)
    end
    frontier=merge(frontier,(;discrimination=(;selection...,blocked)))
    winner=isnothing(selection.winner) ? nothing : candidates[selection.winner].vote
    counts=(;commands=length(active),blocks=length(blocks),attempted,matched,failures,opportunities,
        explorations,joint,masked,aliases,waiting)
    if isnothing(unresolved) && !isempty(frontier.pending)
        unresolved=(;problem=first(frontier.pending).problem,conflict=String[],
                    reason="missing_input",wake="new_visible_input")
    end
    status=remaining<=1 ? "deadline" : !ready ? "withdrawn" : !isnothing(winner) ?
        (mode==:shadow ? "shadow" : "proposal") : !isnothing(unresolved) ? "waiting" : "no_opportunity"
    isnothing(winner) && return (;status,counts,unresolved,choice=nothing,frontier)
    verification=fit_program(d,winner,candidates[selection.winner].indices)
    binding=T.semantic_hash((d.before,winner,verification))
    choice=(;winner...,verification,binding)
    (;status,counts,unresolved,choice,frontier)
end

function offer(before,choice)
    identity=("search_experiment",choice.problem,choice.command)
    question=T.service_question_key(:effect_discrimination,identity)
    probe=(;question,before,choice.command,choice.problem,choice.binding)
    (;action=G.action(choice.command),identity,definition=choice.problem,reason="test_search_experiment",
      search_probe=probe)
end

function prepare(knowledge,d,book,obs,commands,forecasts,route,remaining,groups,build;
        mode=T.search_mode(),readers=nothing,frozen=boundary(knowledge.dependencies,obs,d.before,remaining,build;mode))
    # An earlier consumer can register a dependency. Its ticket remains
    # frozen. Only this later consumer sees the refreshed generation.
    generation=knowledge.dependencies.generation
    generation>=frozen.generation || error("Search crossed knowledge generations")
    snapshot=(;frozen...,generation,phase=:before,anchor=d.anchor)
    data=(;d,book,obs,commands,forecasts,route,remaining,groups,mode,readers)
    T.advance_search!(knowledge,snapshot,ExperimentEvent(:before_use,d.before,data))
end

function before_use(knowledge,snapshot,event)
    (;d,book,obs,commands,forecasts,route,remaining,groups,mode)=event.data
    D.verify_prefix(d,obs,snapshot.prefix)
    index=knowledge.dependencies
    current=boundary(index,obs,d.before,remaining,snapshot.build;mode)
    snapshot==(;current...,phase=:before,anchor=d.anchor) && d.before==event.origin==route.before &&
        d.anchor==book.anchor && (isempty(book.last) || book.last==d.before || isempty(d.samples)) ||
        error("Stale experimental prefix")
    reads=D.source_ids(d)
    capture=get(event.data,:readers,nothing)
    readers=isnothing(capture) ? nothing : reader_pool(d,book,route.offer,groups,index.invalid,knowledge,snapshot)
    result=discover(d,book,obs,commands,forecasts,route,remaining,mode,index.invalid;readers,groups)
    if haskey(book.stats,T.FactorUses.PUBLISHED)
        trial=T.FactorUses.proposal(book,d,representatives(d,commands,obs),forecasts,route,groups,snapshot,index.invalid)
        isnothing(trial) || (result=merge(result,(;factor_trial=trial)))
    end
    if !isempty(d.latest)
        admissible=representatives(d,commands,obs)
        whole=T.RecursiveWholes.proposal(book,d,admissible,route,groups,snapshot,index.invalid)
        isnothing(whole) || (result=merge(result,(;whole_trial=whole)))
        preview=T.RevisionTrials.proposal(book,d,admissible,route,groups,snapshot,index.invalid)
        isnothing(preview) || (result=merge(result,(;revision_preview=preview)))
    end
    isnothing(capture) || (capture[]=readers)
    offers=result.status=="proposal" ? (offer(d.before,result.choice),) : ()
    origins=isnothing(result.choice) ? Union{Nothing,String}[] :
        Union{Nothing,String}[T.confirmation_group(groups,s) for s in result.choice.sources]
    body=(;version=VERSION,before=d.before,d.anchor,snapshot.build,snapshot.catalog,
          snapshot.permissions.mode,snapshot.menu,snapshot.protection,reads,origins,result...)
    (;body...,proposal_inventory=copy(commands),offers)
end

include("ExperimentPayment.jl")
end

search_step!(knowledge,snapshot,event::ExperimentSearch.ReadGapEvent)=
    ExperimentSearch.solve_gap_event(knowledge,snapshot,event)

function search_step!(knowledge,snapshot,event::ExperimentSearch.ExperimentEvent)
    event.kind===:before_use && return ExperimentSearch.before_use(knowledge,snapshot,event)
    event.kind===:receipt && return ExperimentSearch.receipt!(knowledge,snapshot,event)
    error("Unexpected experimental event")
end
