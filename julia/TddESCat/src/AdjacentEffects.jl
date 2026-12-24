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
        for (column,row,prior,observed) in window
            current[row+1,column+1]==prior || error("noncontiguous edit")
            current[row+1,column+1]=observed
        end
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
mutable struct Memory
    previous::Union{Nothing,Change}
    rules::Dict{Tuple{Command,Command},Bank}
    seen::Set{String}
    last_report::NamedTuple
end
Memory()=Memory(nothing,Dict{Tuple{Command,Command},Bank}(),Set{String}(),(;))
function boundary!(memory)
    memory.previous=nothing
    empty!(memory.rules)
    empty!(memory.seen)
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
function proposals(memory,frame,command)
    previous=memory.previous
    isnothing(previous) && return nothing
    bank=get(memory.rules,(previous.command,command),nothing)
    isnothing(bank) && return nothing
    candidates=Dict{NTuple{3,Int},Vector{Tuple{Signature,Edit,Edit}}}()
    for (signature,rule) in bank
        signature==empty_signature() && continue
        phase,operation,guard=signature
        for source in rows_at(previous,phase)
            source in rule.excluded && continue
            matches(guard,source) || continue
            target=apply(source,operation)
            column,row,prior,observed=target
            0<=row<size(frame,1) && 0<=column<size(frame,2) && prior!=observed || continue
            phase<=1 && frame[row+1,column+1]!=prior && continue
            address=(phase,column,row)
            push!(get!(Vector{Tuple{Signature,Edit,Edit}},candidates,address),(signature,source,target))
        end
    end
    (;bank,candidates)
end

empty_signature()=(0,(0,0),(-2,-2,-2,-2))
function freeze(memory,frame,command)
    previous=memory.previous
    output=NTuple{5,Int}[]
    reads=Set{String}()
    confirmed=NTuple{5,Int}[]
    proven=0
    conflicts=0
    expects_empty=false
    proof=NamedTuple[]
    deployed=proposals(memory,frame,command)
    if !isnothing(deployed)
        push!(reads,previous.before,previous.event)
        bank=deployed.bank
        if isempty(previous.endpoint) && haskey(bank,empty_signature())
            empty_rule=bank[empty_signature()]
            expects_empty=empty_rule.refutations==0
            union!(reads,empty_rule.origin,empty_rule.witnesses)
        end
        used=Set{Signature}()
        for address in sort!(collect(keys(deployed.candidates)))
            alternatives=deployed.candidates[address]
            target=first(alternatives)[3]
            for (signature,_,_) in alternatives
                rule=bank[signature]
                union!(reads,rule.origin,rule.witnesses)
                push!(used,signature)
            end
            if !all(candidate->candidate[3]==target,alternatives)
                conflicts+=1
                continue
            end
            phase=first(address)
            push!(output,(phase,target...))
            if phase==0 && any(candidate->bank[candidate[1]].confirmations>0 &&
                    bank[candidate[1]].refutations==0,alternatives)
                proven+=1
                push!(confirmed,(phase,target...))
            end
        end
        for signature in sort!(collect(used))
            rule=bank[signature]
            push!(proof,(;signature,rule.origin,rule.support,rule.confirmations,rule.refutations))
        end
    end
    count_net=count(row->first(row)==0,output)
    (;command,edits=output,confirmed,expects_empty,predicted=count_net,proven,conflicts,proof,reads=sort!(collect(reads)))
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
    deployed=proposals(memory,frame,change.command)
    isnothing(deployed) && return NamedTuple[]
    bank=deployed.bank
    outcomes=Dict{Signature,Tuple{Int,Int}}()
    observed=Set(change.endpoint) # net and phase windows have separate domains
    windows=Set.(change.windows)
    if isempty(memory.previous.endpoint) && haskey(bank,empty_signature())
        outcomes[empty_signature()]=isempty(change.endpoint) ? (1,0) : (0,1)
    end
    for alternatives in values(deployed.candidates), (signature,source,target) in alternatives
        phase=first(signature)
        valid=phase==0 ? target in observed : phase<=length(windows) && target in windows[phase]
        positive,negative=get(outcomes,signature,(0,0))
        outcomes[signature]=valid ? (positive+1,negative) : (positive,negative+1)
        valid || push!(bank[signature].excluded,source)
    end
    changes=NamedTuple[]
    for signature in sort!(collect(keys(outcomes)))
        rule=bank[signature]
        positive,negative=outcomes[signature]
        rule.confirmations+=Int(positive>0 && negative==0)
        rule.refutations+=Int(negative>0)
        push!(rule.witnesses,change.event)
        push!(changes,(;signature,positive,negative,rule.origin))
    end
    changes
end

function observe!(memory,change::Change,frame)
    previous=memory.previous
    if !isnothing(previous) && (previous.event!=change.before || previous.extent!=change.extent)
        boundary!(memory)
        previous=nothing
    end
    change.event in memory.seen && error("duplicate event")
    push!(memory.seen,change.before,change.event)
    summaries=NamedTuple[]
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
    memory.previous=change
    memory.last_report=(;pairs=Int(!isnothing(previous)),chained,
        abstractions=count(row->row.field!="residual" && row.field!="same",summaries),
        revisions=count(row->row.negative>0,verdicts),summaries,verdicts)
end

"""Prioritize an actual local effect only among proposals the caller has already tied."""
function choose(memory,frame,commands)
    isempty(commands) && error("empty action menu")
    forecasts=[freeze(memory,frame,command) for command in commands]
    scores=[(prediction.proven,-prediction.conflicts) for prediction in forecasts]
    chosen=maximum(first,scores)>0 ? argmax(scores) : 1
    selected=forecasts[chosen]
    target=selected.confirmed
    route=(;baseline=first(commands),proposal=commands[chosen],changed=chosen!=1,
        scores,commands,target,reads=sort!(unique!(reduce(vcat,[row.reads for row in forecasts]))))
    (;index=chosen,forecast=selected,route)
end
end # module
