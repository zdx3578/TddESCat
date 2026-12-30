"""Concrete public changes, adjacent anti-unification and pre-action deployment.
No environment, object label, connected component or game identifier is an input.
Coordinates are zero based. Phase zero denotes the net change only.
"""
module AdjacentEffects

const Edit = NTuple{4,Int}
const Command = NTuple{3,Int}
const Operation = NTuple{2,Int}
const Fields = ("same","column","row","before","after")
struct Change
    event::String
    before::String
    command::Command
    extent::Tuple{Int,Int}
    windows::Vector{Vector{Edit}}
    endpoint::Vector{Edit}
end

function edits(before,after)
    size(before)==size(after) || error("incomparable extent")
    result=Edit[]
    for column in axes(before,2), row in axes(before,1)
        prior=before[row,column]
        observed=after[row,column]
        prior==observed || push!(result,(column-1,row-1,prior,observed))
    end
    result
end

function transition(event,before,command,initial,windows)
    isempty(windows) && error("absent public frame")
    current=copy(initial)
    for window in windows
        write_edits!(current,window)
    end
    Change(event,before,command,size(initial),windows,edits(initial,current)),current
end

function concrete(event,before,command,initial,frames)
    windows=Vector{Edit}[]
    prior=initial
    for frame in frames
        push!(windows,edits(prior,frame))
        prior=frame
    end
    change,current=transition(event,before,command,initial,windows)
    current==last(frames) || error("lossy public transition")
    change
end

# An operation replaces exactly one field. Only coordinates support subtraction.
project(edit,field)=Base.setindex(edit,-1,field)
function apply(edit,operation)
    field,parameter=operation
    field==0 && return edit
    Base.setindex(edit,field<=2 ? edit[field]+parameter : parameter,field)
end
function condition(rows,operation)
    example=first(rows)
    guard=example
    path=Int[]
    # First allow the varying coordinate to bind relative to a new input.
    field=first(operation)
    if field in (1,2)
        guard=project(guard,field)
        push!(path,field)
    end
    for index in 1:4
        guard[index]==-1 && continue
        if any(row->row[index]!=example[index],rows)
            guard=project(guard,index)
            push!(path,index)
        end
    end
    guard,path
end
matches(guard,edit)=all(index->guard[index]==-1 || guard[index]==edit[index],1:4)

"""Discover common changes without treating rank, color or connectedness as identity.
Equal rows come first. Each remaining edge relaxes a single field. Equal-support
rivals for a source or destination remain literal residuals.
"""
function compare_changes(earlier::Vector{Edit},later::Vector{Edit})
    left=Set(earlier)
    right=Set(later)
    shared=intersect(left,right)
    setdiff!(left,shared)
    setdiff!(right,shared)
    groups=Dict{Operation,Vector{Edit}}()
    isempty(shared) || (groups[(0,0)]=sort!(collect(shared)))
    candidates=Dict{Operation,Vector{Edit}}()
    if !isempty(left) && !isempty(right)
        index=Dict{Edit,Vector{Int}}()
        for field in 1:4
            empty!(index)
            for target in right
                push!(get!(Vector{Int},index,project(target,field)),target[field])
            end
            for source in left
                values=get(index,project(source,field),nothing)
                isnothing(values) && continue
                for value in values
                    parameter=field<=2 ? value-source[field] : value
                    push!(get!(Vector{Edit},candidates,(field,parameter)),source)
                end
            end
        end
    end
    # Maximum common support, with one-to-one usage on both sides. Do not
    # resolve ambiguity by relying on dictionary or pixel iteration order.
    best_from=Dict{Edit,Int}()
    best_to=Dict{Edit,Int}()
    function offer!(best,key,amount)
        prior=get(best,key,0)
        amount>abs(prior) ? (best[key]=amount) :
            amount==abs(prior) && (best[key]=-amount)
    end
    for (operation,sources) in candidates
        for source in sources
            offer!(best_from,source,length(sources))
            offer!(best_to,apply(source,operation),length(sources))
        end
    end
    for (operation,sources) in candidates
        for source in sources
            target=apply(source,operation)
            best_from[source]==best_to[target]==length(sources) || continue
            push!(get!(Vector{Edit},groups,operation),source)
            delete!(left,source)
            delete!(right,target)
        end
    end
    # Reconstruct both sides including every residual. The original rows never
    # become a condition for admission to another pair.
    first_image=copy(left)
    second_image=copy(right)
    for (operation,sources) in groups
        sort!(sources)
        union!(first_image,sources)
        union!(second_image,(apply(source,operation) for source in sources))
    end
    length(first_image)==length(earlier) && length(second_image)==length(later) &&
        all(in(first_image),earlier) && all(in(second_image),later) || error("incomplete local decomposition")
    (;groups,left=length(left),right=length(right),shared=length(shared))
end

const Signature = Tuple{Int,Operation,Edit}
mutable struct Rule
    origin::Tuple{String,String,String}
    support::Int
    confirmations::Int
    refutations::Int
    excluded::Set{Edit}
    witnesses::Vector{String}
end
const Bank = Dict{Signature,Rule}
# A second abstraction operates on rules discovered in different adjacent
# pairs. Indexing does not couple their acceptance. Two distinct actual
# bindings are needed to remove one command literal. The new hypothesis has
# its own independent counterexamples, and cannot overwrite a specific rule.
const Context = Tuple{Command,Command}
const Projection = Tuple{Context,Signature}
function command_projections(context)
    projections=Tuple{Int,Context}[]
    for side in 1:2
        command=context[side]
        for field in 1:3
            command[field]<0 && continue
            coarser=Base.setindex(context,Base.setindex(command,-2,field),side)
            push!(projections,((side-1)*3+field,coarser))
        end
    end
    projections
end

include("DistinctionCover.jl")
include("FrameFibers.jl")
include("EffectTransfer.jl")
include("ContextEffects.jl")
include("ActionFrameDiff.jl")
include("ProcessViews.jl")
include("FamilyGeometry.jl")
include("ChangeExpressions.jl")
include("ReadSynthesis.jl")
include("ReadRequirements.jl")
include("ChangePrograms.jl")
include("EffectFactors.jl")
include("CommonMatching.jl")
include("CommonActions.jl")
include("GeneratedEffects.jl")
include("ProcessConditions.jl")
include("HoldConditions.jl")
include("CommonBindings.jl")
include("ControlComparisons.jl")
include("RecursiveQuotients.jl")
include("QuotientControl.jl")
const ACTIVE_QUOTIENT = Base.ScopedValues.ScopedValue{Union{Nothing,ActionKernel}}(nothing)
mutable struct Memory
    previous::Union{Nothing,Change}
    rules::Dict{Tuple{Command,Command},Bank}
    seen::Set{String}
    last_report::NamedTuple
    examples::Dict{Projection,Tuple{Context,NTuple{3,String},Vector{Readout}}}
    alternatives::Dict{String,Dict{Command,Vector{Change}}}
    revisions::Dict{Projection,Revision}
    fibers::Dict{Command,FrameFibers}
    solve::Function
    history::CommonHistory
    generated::GeneratedEffects
    quotient::Union{Nothing,QuotientLearning}
end
Memory(;solve=julia_cover,quotient=ACTIVE_QUOTIENT[])= Memory(nothing,Dict{Context,Bank}(),Set{String}(),(;),
    Dict{Projection,Tuple{Context,NTuple{3,String},Vector{Readout}}}(),Dict{String,Dict{Command,Vector{Change}}}(),
    Dict{Projection,Revision}(),Dict{Command,FrameFibers}(),solve,CommonHistory(),GeneratedEffects(),
    isnothing(quotient) ? nothing : QuotientLearning(quotient))
function lift!(memory,context,signature,origin,promotions,rows,frame)
    for (field,coarser) in command_projections(context)
        identity=(coarser,signature)
        prior=get(memory.examples,identity,nothing)
        if isnothing(prior)
            seed=Readout[readout(context,coarser,memory.previous,signature[1],source,frame) for source in rows]
            memory.examples[identity]=(context,origin,seed)
        elseif prior[1]!=context
            bank=get!(Bank,memory.rules,coarser)
            if !haskey(bank,signature)
                bank[signature]=Rule(prior[2],2,0,0,Set{Edit}(),collect(origin))
                # Both creating pairs are positive examples of the projection,
                # never independent confirmation for control.
                problem=get!(Revision,memory.revisions,identity)
                union!(problem.accepted,prior[3])
                for source in rows
                    push!(problem.accepted,readout(context,coarser,memory.previous,signature[1],source,frame))
                end
                push!(promotions,(;field,coarser,signature,first_pair=prior[2],second_pair=origin))
            end
        end
    end
end
function applicable(memory,context)
    # Keep separate provenance for each projected command. Only a concrete
    # rule for this exact signature supersedes its generalizations.
    bank=Dict{Projection,Rule}()
    exact=get(memory.rules,context,nothing)
    if !isnothing(exact)
        for (signature,rule) in exact
            bank[(context,signature)]=rule
        end
    end
    for (_,coarser) in command_projections(context)
        other=get(memory.rules,coarser,nothing)
        isnothing(other) && continue
        for (signature,rule) in other
            !isnothing(exact) && haskey(exact,signature) && continue
            bank[(coarser,signature)]=rule
        end
    end
    isempty(bank) ? nothing : bank
end
function boundary!(memory;retain_level=false)
    if retain_level
        isnothing(memory.previous) || interrupt_generated!(memory.generated)
    else
        memory.generated=GeneratedEffects()
    end
    if !isnothing(memory.quotient)
        old=memory.quotient
        memory.quotient=QuotientLearning(old.worker)
        # Index immutable local facts across a temporal discontinuity.
        # All predictions, permission and trial credit start afresh.
        retain_level && (memory.quotient.responses=old.responses)
    end
    memory.history=CommonHistory()
    memory.previous=nothing
    empty!(memory.rules)
    empty!(memory.seen)
    empty!(memory.examples)
    empty!(memory.revisions)
    empty!(memory.fibers)
    empty!(memory.alternatives)
    memory.last_report=(;)
    nothing
end

function rows_at(change,phase)
    phase==0 && return change.endpoint
    phase<=length(change.windows) ? change.windows[phase] : Edit[]
end
function continuity(earlier,later)
    previous_end=Dict((edit[1],edit[2])=>edit[4] for edit in earlier.endpoint)
    chained=0
    for edit in later.endpoint
        prior=get(previous_end,(edit[1],edit[2]),nothing)
        isnothing(prior) && continue
        prior==edit[3] || error("wrong middle frame")
        chained+=1
    end
    chained
end

# An address receiving rival values remains uncommitted. A predictor sees only
# the preceding real change, the public input, and the requested legal command.
function proposals(memory,frame,command;training=false)
    previous=memory.previous
    isnothing(previous) && return nothing
    command[1]==7 && return nothing
    context=(previous.command,command)
    bank=applicable(memory,context)
    isnothing(bank) && return nothing
    candidates=Dict{NTuple{3,Int},Vector{Tuple{Projection,Edit,Edit}}}()
    for (key,rule) in bank
        scope,signature=key
        signature==empty_signature() && continue
        phase,operation,guard=signature
        for source in rows_at(previous,phase)
            scope==context && source in rule.excluded && continue
            matches(guard,source) || continue
            target=apply(source,operation)
            column,row,prior,observed=target
            0<=row<size(frame,1) && 0<=column<size(frame,2) && prior!=observed || continue
            phase<=1 && frame[row+1,column+1]!=prior && continue
            if !training && scope!=context && haskey(memory.revisions,key)
                values=readout(context,scope,previous,phase,source,frame)
                permits(memory.revisions[key],values) || continue
            end
            address=(phase,column,row)
            push!(get!(Vector{Tuple{Projection,Edit,Edit}},candidates,address),(key,source,target))
        end
    end
    (;bank,candidates)
end

empty_signature()=(0,(0,0),(-2,-2,-2,-2))
function freeze(memory,frame,command;unchanged=nothing,contested=Set{Tuple{Int,Int}}())
    previous=memory.previous
    output=NTuple{5,Int}[]
    reads=Set{String}()
    confirmed=NTuple{5,Int}[]
    empty!(contested)
    conflicts=0
    expects_empty=false
    proof=NamedTuple[]
    deployed=proposals(memory,frame,command)
    if !isnothing(deployed)
        push!(reads,previous.before,previous.event)
        bank=deployed.bank
        empty_key=((previous.command,command),empty_signature())
        if isempty(previous.endpoint) && haskey(bank,empty_key)
            empty_rule=bank[empty_key]
            expects_empty=empty_rule.refutations==0
            union!(reads,empty_rule.origin,empty_rule.witnesses)
        end
        # A rejection can suppress the entire prediction. Its sources must
        # remain dependencies even when there is no positive output.
        for rule in values(bank)
            union!(reads,rule.origin,rule.witnesses)
        end
        used=Set{Projection}()
        for address in sort!(collect(keys(deployed.candidates)))
            alternatives=deployed.candidates[address]
            context=(previous.command,command)
            if any(candidate->first(candidate[1])==context,alternatives)
                filter!(candidate->first(candidate[1])==context,alternatives)
            end
            target=first(alternatives)[3]
            for (key,_,_) in alternatives
                push!(used,key)
            end
            if !all(candidate->candidate[3]==target,alternatives)
                first(address)==0 && push!(contested,Base.tail(address))
                conflicts+=1
                continue
            end
            phase=first(address)
            push!(output,(phase,target...))
            if phase==0 && any(candidate->bank[candidate[1]].confirmations>0 &&
                    bank[candidate[1]].refutations==0,alternatives)
                push!(confirmed,(phase,target...))
            end
        end
        for key in sort!(collect(used))
            scope,signature=key
            rule=bank[key]
            mask=haskey(memory.revisions,key) ? memory.revisions[key].mask : 0
            push!(proof,(;signature,scope,mask,rule.origin,rule.support,rule.confirmations,rule.refutations))
        end
    end
    if !isnothing(memory.quotient) && isnothing(unchanged)
        unchanged=falses(size(frame))
    end
    expects_empty,added,recurrent=complete_endpoint!(output,confirmed,reads,memory,command,frame,
                                                     expects_empty,contested;unchanged)
    quotient=integrate_quotient!(memory,frame,command,output,reads,unchanged,contested,recurrent,expects_empty)
    if !isnothing(quotient)
        added+=length(quotient.extra)
        expects_empty=(expects_empty || quotient.enabled) && !any(edit->first(edit)==0,output)
    end
    sort!(output)
    sort!(confirmed)
    count_net=count(row->first(row)==0,output)
    result=(;command,edits=output,confirmed,expects_empty,predicted=count_net,proven=length(confirmed),conflicts,proof,added,recurrent,reads=sort!(collect(reads)))
    isnothing(quotient) ? result : merge(result,(;quotient))
end

# Check a public commitment without recalculating it after the action.
function settle(forecast,change)
    Tuple(forecast.command)==change.command || error("precommitted command mismatch")
    actual=Set(change.endpoint)
    predicted=Set{Edit}()
    phase_hits=0
    phase_claims=0
    for row in forecast.edits
        phase,column,vertical,prior,observed=row
        edit=(column,vertical,prior,observed)
        if phase==0
            push!(predicted,edit)
        else
            phase_claims+=1
            phase_hits+=Int(edit in rows_at(change,phase))
        end
    end
    hits=length(intersect(actual,predicted))
    covered=!isempty(predicted) || forecast.expects_empty
    (;covered,predicted=length(predicted),hits,missed=length(actual)-hits,
        wrong=length(predicted)-hits,exact=covered && predicted==actual,
        phase_claims,phase_hits,changed=length(actual),windows=length(change.windows))
end

# Evaluate each previously executable hypothesis on this actual transition,
# even when a competing answer prevented a public commitment. No other bank
# is inspected or changed. Exceptions belong to one rule and one input edit.
function revise!(memory,frame,change)
    deployed=proposals(memory,frame,change.command;training=true)
    isnothing(deployed) && return NamedTuple[]
    bank=deployed.bank
    context=(memory.previous.command,change.command)
    outcomes=Dict{Projection,Tuple{Int,Int}}()
    observed=Set(change.endpoint)
    windows=Set.(change.windows)
    touched=Set{Projection}()
    empty_key=(context,empty_signature())
    if isempty(memory.previous.endpoint) && haskey(bank,empty_key)
        outcomes[empty_key]=isempty(change.endpoint) ? (1,0) : (0,1)
    end
    for alternatives in values(deployed.candidates), (key,source,target) in alternatives
        scope,signature=key
        phase=first(signature)
        valid=phase==0 ? target in observed : phase<=length(windows) && target in windows[phase]
        positive,negative=get(outcomes,key,(0,0))
        outcomes[key]=valid ? (positive+1,negative) : (positive,negative+1)
        if scope==context
            valid || push!(bank[key].excluded,source)
        else
            problem=get!(Revision,memory.revisions,key)
            data=readout(context,scope,memory.previous,phase,source,frame)
            population=valid ? problem.accepted : problem.rejected
            if !(data in population)
                push!(population,data)
                push!(touched,key)
            end
        end
    end
    problems=[memory.revisions[key] for key in sort!(collect(touched))]
    filter!(problem->!isempty(problem.rejected) && !isempty(problem.accepted),problems)
    if !isempty(problems)
        answers=memory.solve(problems)
        length(problems)==length(answers) || error("incomplete conflict cover")
        foreach(install_cover!,problems,answers)
    end
    changes=NamedTuple[]
    for key in sort!(collect(keys(outcomes)))
        scope,signature=key
        rule=bank[key]
        positive,negative=outcomes[key]
        rule.confirmations+=Int(positive>0 && negative==0)
        rule.refutations+=Int(negative>0)
        append!(rule.witnesses,(memory.previous.before,memory.previous.event,change.event))
        mask=haskey(memory.revisions,key) ? memory.revisions[key].mask : 0
        push!(changes,(;signature,scope,mask,positive,negative,rule.origin))
    end
    changes
end
function observe!(memory,change::Change,frame;menu=Int[],response_roots=String[],index_response=true)
    previous=memory.previous
    if !isnothing(previous) && (previous.event!=change.before || previous.extent!=change.extent)
        boundary!(memory)
        previous=nothing
    end
    change.event in memory.seen && error("duplicate event")
    1<=first(change.command)<=6 || error("isolated command in continuous observations")
    push!(memory.seen,change.before,change.event)
    inputs=get!(Dict{Command,Vector{Change}},memory.alternatives,String(copy(vec(frame))))
    push!(get!(Vector{Change},inputs,change.command),change)
    summaries=NamedTuple[]
    promotions=NamedTuple[]
    verdicts=NamedTuple[]
    chained=0
    if !isnothing(previous)
        chained=continuity(previous,change)
        verdicts=revise!(memory,frame,change)
        bank=get!(Bank,memory.rules,(previous.command,change.command))
        origin=(previous.before,previous.event,change.event)
        for phase in 0:max(length(previous.windows),length(change.windows))
            earlier=rows_at(previous,phase)
            later=rows_at(change,phase)
            result=compare_changes(earlier,later)
            if phase==0 && isempty(earlier) && isempty(later)
                rule=get!(bank,empty_signature()) do
                    Rule(origin,0,0,0,Set{Edit}(),String[])
                end
                rule.support+=1
            end
            for operation in sort!(collect(keys(result.groups)))
                rows=result.groups[operation]
                guard,path=condition(rows,operation)
                all(source->matches(guard,source),rows) || error("lost binding")
                signature=(phase,operation,guard)
                rule=get!(bank,signature) do
                    Rule(origin,0,0,0,Set{Edit}(),String[])
                end
                rule.support+=1
                lift!(memory,(previous.command,change.command),signature,origin,promotions,rows,frame)
                push!(summaries,(;phase,field=Fields[1+operation[1]],parameter=operation[2],
                    support=length(rows),guard,path,left=result.left,right=result.right,
                    example=first(rows),image=apply(first(rows),operation),seen=rule.support))
            end
            if isempty(result.groups)
                push!(summaries,(;phase,field="residual",parameter=0,support=0,
                    guard=nothing,path=Int[],left=result.left,right=result.right,
                    example=nothing,image=nothing,seen=0))
            end
        end
    end
    learn_quotient!(memory,change,frame;menu,response_roots,index_response)
    learn_sites!(memory,change,frame)
    index_change!(memory.history,change,frame;menu)
    memory.previous=change
    memory.last_report=(;promotions,pairs=Int(!isnothing(previous)),chained,
        abstractions=count(row->row.field!="residual" && row.field!="same",summaries),
        revisions=count(row->row.negative>0,verdicts),summaries,verdicts)
end

"""Prioritize an actual local effect only among proposals the caller has already tied."""
function choose(memory,frame,commands;menu=nothing,equalize=local_equalizer)
    isempty(commands) && error("empty action menu")
    forecasts=[freeze(memory,frame,command) for command in commands]
    # Suppress a target if another candidate already predicts the same edit
    # or another real command produced it on the identical public screen.
    # Unknown alternatives are not negative causal evidence.
    alternatives=get(memory.alternatives,String(copy(vec(frame))),nothing)
    observations=Tuple{Command,Edit}[]
    evidence=String[]
    if !isnothing(alternatives)
        for (command,changes) in alternatives, change in changes
            push!(evidence,change.before,change.event)
            append!(observations,((command,edit) for edit in change.endpoint))
        end
    end
    if isnothing(memory.quotient)
        isnothing(ACTIVE_QUOTIENT[]) || error("Missing worker for live adjacent control")
        # Standalone non-native effect experiments have no quotient worker.
        owners=Dict{NTuple{5,Int},Set{Command}}()
        for prediction in forecasts, edit in prediction.edits
            first(edit)==0 && push!(get!(Set{Command},owners,edit),prediction.command)
        end
        for (command,edit) in observations
            push!(get!(Set{Command},owners,(0,edit...)),command)
        end
        targets=[[edit for edit in prediction.confirmed if length(owners[edit])==1] for prediction in forecasts]
        scores=[(length(targets[index]),prediction.proven,-prediction.conflicts)
            for (index,prediction) in enumerate(forecasts)]
        chosen=maximum(first,scores)>0 ? argmax(scores) : 1
        target=targets[chosen]
        promotion=nothing
    else
        (;chosen,scores,target,promotion)=adjacent_decision(memory.quotient.worker,memory.previous,
            forecasts,observations)
    end
    prepared=nothing
    rejection=nothing
    if !isnothing(promotion)
        isnothing(menu) && error("quotient control requires the public action menu")
        proposal=commands[promotion.index]
        complete=prepare_quotient(memory,frame,menu,proposal,equalize)
        append!(evidence,complete.generated.prediction.reads)
        if verify_quotient_goal(complete,promotion.targets)
            prepared=complete
        else
            rejection=(;proposal,targets=promotion.targets,
                missing=setdiff(promotion.targets,complete.generated.prediction.edits))
            promotion=nothing
        end
    end
    isnothing(promotion) || (chosen=promotion.index)
    selected=forecasts[chosen]
    isnothing(promotion) || (target=promotion.targets)
    route=(;baseline=first(commands),proposal=commands[chosen],changed=chosen!=1,
        scores,commands,target,excluded=selected.proven-scores[chosen][1],
        reads=sort!(unique!([evidence;reduce(vcat,[row.reads for row in forecasts])])))
    if !isnothing(promotion)
        route=merge(route,(;quotient=promotion.reason,without_distinction=promotion.without_distinction))
    end
    isnothing(rejection) || (route=merge(route,(;quotient_rejection=rejection)))
    result=(;index=chosen,forecast=selected,route)
    isnothing(prepared) ? result : merge(result,(;prepared))
end

# Capture scalar sizes at the actual issue boundary. Never traverse a rule
# product or call a learner from the observer. Counts belong to this bank,
# which can be rebuilt or replaced, so successive readings are not additive.
function capacity_reading(memory::Memory,before,command::Command)
    learner=memory.quotient
    prefix=(;version=1,before,command,
        learned_through=isnothing(memory.previous) ? nothing : memory.previous.event,
        evidence=length(memory.seen),revision_scopes=length(memory.revisions),
        adjacent_banks=length(memory.rules))
    isnothing(learner) && return merge(prefix,(;quotient=nothing,native=nothing))
    size_of(bank)=sum(length,values(bank);init=0)
    worker=learner.worker
    # Record completed requests only. Never retain references to mutable traffic or proofs.
    counters,native=lock(worker.guard) do
        operations=Dict(ACTION_OPERATIONS[i]=>row[1] for (i,row) in enumerate(worker.traffic) if row[1]>0)
        modes=Dict(string(mode)=>row[1] for (mode,row) in worker.authority_traffic)
        (;native_calls=worker.native_calls,cache_hits=worker.cache_hits,native_failures=worker.failures,
          sent_bytes=worker.sent,received_bytes=worker.received),
        (;session=worker.session,sequence=worker.sequence,operations,modes)
    end
    quotient=(;response_events=length(learner.responses.records),counters...,
        samples=size_of(learner.samples),member_samples=size_of(learner.members.samples),
        endpoint_rules=size_of(learner.rules),member_rules=size_of(learner.members.rules),
        trials=length(learner.trials),ports=length(learner.members.ports),
        work=Dict(String(key)=>value for (key,value) in learner.counts))
    merge(prefix,(;quotient,native))
end
end # module
