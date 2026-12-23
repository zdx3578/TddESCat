# An action effect is a claim about observations. It grants no authority to
# dispatch a command. Coordinates and phase indices are public and zero based.
const ACTION_EFFECT_TASK_VERSION=1

function effect_phase(index=nothing)
    isnothing(index) && return (;kind="final",index=nothing)
    strict_integer(index) && index>=0 || throw(ArgumentError("Invalid public phase"))
    return (;kind="indexed",index=Int(index))
end

"""Freeze only the previous confirmed public frame and the proposed action.
The byte string owns its storage. Event names are provenance, never features."""
function freeze_effect_input(prior,action)
    e,obs=prior.event,prior.observation
    frame=last(obs.frames)
    e["completion"]=="confirmed" && positive_integer(e["sequence"]) &&
        !isempty(frame) && all(n->n<=256,size(frame)) || error("Invalid effect predecessor")
    id=action["id"]
    strict_integer(id) && 1<=id<=7 && id in obs.available_actions ||
        throw(ArgumentError("Unavailable effect command"))
    if id==6
        length(action)==3 && all(k->coord(get(action,k,nothing)),("x","y")) ||
            throw(ArgumentError("Missing screen binding"))
    else
        length(action)==1 || throw(ArgumentError("Unexpected action parameter"))
    end
    pixels=String(copy(vec(frame)))
    scope=(;before=e["event_id"],cutoff=e["sequence"],source=e["response_blob"],
        command=action_key(action),extent=size(frame),frame=content_hash(codeunits(pixels)),
        purpose="public_phase",version=ACTION_EFFECT_TASK_VERSION)
    return (;scope,pixels)
end

@inline function effect_pixel(input,x,y)
    h,w=input.scope.extent
    0<=x<w && 0<=y<h || throw(BoundsError(input.scope.extent,(x,y)))
    return Int(codeunit(input.pixels,x*h+y+1))
end

"""View adjacent and cumulative differences in the original receipt.
A missing alignment, including after a size change, is never an empty delta."""
function effect_phase_views(pattern;endpoint_view=nothing)
    endpoints=receipt_endpoint_edits(pattern,endpoint_view;reader=:action_effect_task)
    return [(;phase=effect_phase(i-1),extent=w.after_size,alignment=string(w.alignment),
        adjacent=w.alignment==:aligned ? w.edits : nothing,from_before=endpoints[i])
        for (i,w) in pairs(pattern.windows)]
end

# A closed empty relation and a scalar of cardinality zero have different
# truth conditions. A closed empty *write* domain says nothing about holds.
struct EffectRelationTarget
    rows::Set{Tuple}
    complete::Bool
end
EffectRelationTarget(rows;complete=true)=EffectRelationTarget(Set{Tuple}(rows),complete)

function output_verdict(table,expected::EffectRelationTarget)
    expected.complete && table.enumerated && table.domain_complete && table.witnesses_complete &&
        !isnothing(table.completion_ref) ||
        return :unknown
    return keys(table.rows)==expected.rows ? :supported : :refuted
end

"""Merge contributions with the same target without deciding contested writes.
Every contribution is (x, y, value, source). Explicit old values mean observed
holds. Unknown sites, including the entire complement of a local prediction,
remain uncommitted. Compact full coverage requires a row for every site."""
function phase_write_relation(input,phase,rows;closed=true)
    effect_phase(phase.index)==phase || throw(ArgumentError("Phase identity"))
    by_cell=Dict{Pixel,Dict{Int,Set{String}}}()
    for (x,y,value,source) in rows
        all(strict_integer,(x,y,value)) && relation_value("Color",value) &&
            source isa String && !isempty(source) || throw(ArgumentError("Invalid prediction row"))
        effect_pixel(input,x,y)
        options=get!(Dict{Int,Set{String}},by_cell,(x,y))
        push!(get!(Set{String},options,value),source)
    end
    writes=ResponseWrite[]
    holds=Pixel[]
    conflicts=NamedTuple[]
    # A common proof is stored once, with additional support runs only
    # when the proof changes. Never collapse independent alternatives.
    proofs=NamedTuple[]
    for point in sort!(collect(keys(by_cell)))
        options=by_cell[point]
        if length(options)>1
            push!(conflicts,(;point,options=[(;value,proof=sort!(collect(options[value])))
                for value in sort!(collect(keys(options)))]))
            continue
        end
        value,refs=only(options)
        old=effect_pixel(input,point...)
        old==value ? push!(holds,point) : push!(writes,(point...,old,value))
        proof=sort!(collect(refs))
        if isempty(proofs) || last(proofs).proof!=proof
            push!(proofs,(;first=point,proof))
        end
    end
    full=closed && isempty(conflicts) && length(by_cell)==prod(input.scope.extent)
    return (;phase,closed,full,writes,holds=full ? Pixel[] : holds,conflicts,proofs)
end

function freeze_effect_contract(input,relations;end_count=nothing,trace=(;))
    isnothing(end_count) || positive_integer(end_count) || throw(ArgumentError("Invalid phase count"))
    allunique(r.phase for r in relations) || error("Repeated phase")
    length(relations)>1 && any(r->isnothing(r.phase.index),relations) &&
        error("Do not count final and indexed predictions in the same trajectory")
    all(r->isnothing(end_count) || isnothing(r.phase.index) || r.phase.index<end_count,relations) ||
        error("Phase beyond declared end")
    input.scope.command[1]!=7 || isempty(relations) && isnothing(end_count) ||
        error("Isolated action effect")
    base=(;input.scope,end_count,relations,trace)
    return (;base...,seal=semantic_hash(base))
end

function effect_cell_changes(edits)
    length(edits)%4==0 || error("Invalid receipt edits")
    return Dict{Pixel,Int}((edits[i],edits[i+1])=>edits[i+3] for i in 1:4:length(edits))
end

function judge_effect_phase(input,r,views)
    phase=r.phase
    n=prod(input.scope.extent)
    i=isnothing(phase.index) ? length(views) : phase.index+1
    count_cells=r.full ? n : length(r.writes)+length(r.holds)
    status=i>length(views) ? "missing_phase" : isnothing(views[i].from_before) ? "unaligned" :
        !r.closed ? "incomplete" : !isempty(r.conflicts) ? "contested" :
        iszero(count_cells) ? "uncommitted" : "judged"
    i<=length(views) && !isnothing(views[i].from_before) && r.closed ||
        return (;phase,status,eligible=0,committed=0,score=nothing)
    actual=effect_cell_changes(views[i].from_before)
    targets=Set{Pixel}()
    extra=Pixel[]
    wrong=Pixel[]
    for (x,y,old,value) in r.writes
        old==effect_pixel(input,x,y) && old!=value && (x,y) ∉ targets ||
            error("Changed effect preimage")
        push!(targets,(x,y))
        if !haskey(actual,(x,y))
            push!(extra,(x,y))
        elseif actual[(x,y)]!=value
            push!(wrong,(x,y))
        end
    end
    held=Set(r.holds)
    missing=Pixel[]
    outside=Pixel[]
    for p in sort!(collect(keys(actual)))
        p in targets && continue
        push!(r.full || p in held ? missing : outside,p)
    end
    score=(;changed=length(actual),predicted=length(targets),correct=length(targets)-length(extra)-length(wrong),
        extra,wrong,missing,outside,correct_holds=count_cells-length(targets)-length(missing))
    if status=="judged"
        status=!isempty(extra) || !isempty(wrong) || !isempty(missing) ? "refuted" :
            r.full ? "supported" : "local_support"
    end
    return (;phase,status,eligible=n,committed=count_cells,score)
end

"""Settle once against the confirmed successor. Recompute the predecessor
binding before looking at the new windows. Never score an absent claim."""
function judge_effect_relation(contract,prior,entry,pattern;endpoint_view=nothing)
    input=freeze_effect_input(prior,entry.event["action"])
    contract.scope==input.scope && contract.seal==semantic_hash(Base.structdiff(contract,(;seal=nothing))) ||
        error("Changed effect commitment")
    e=entry.event
    e["completion"]=="confirmed" && e["before_ref"]==pattern.before==contract.scope.before &&
        e["sequence"]>contract.scope.cutoff && e["event_id"]==pattern.event &&
        entry.observation.action==e["action"] && length(pattern.windows)==length(entry.observation.frames) ||
        error("Unbound effect receipt")
    views=effect_phase_views(pattern;endpoint_view)
    observed=[(;v.phase,v.extent,v.alignment,adjacent=isnothing(v.adjacent) ? nothing : length(v.adjacent)÷4,
        from_before=isnothing(v.from_before) ? nothing : length(v.from_before)÷4) for v in views]
    verdicts=[judge_effect_phase(input,r,views) for r in contract.relations]
    end_status=isnothing(contract.end_count) ? "open" :
        length(views)==contract.end_count ? "supported" : "refuted"
    indexed=Set(r.phase.index for r in contract.relations if r.phase.kind=="indexed")
    uncovered=[i-1 for i in eachindex(views) if i-1 ∉ indexed]
    wrong=end_status=="refuted" || any(v->v.status in ("refuted","missing_phase"),verdicts)
    complete=end_status=="supported" && isempty(uncovered) && all(v->v.status=="supported",verdicts)
    status=input.scope.command[1]==7 ? "isolated" : pattern.boundary!=:continuous ? "boundary" :
        wrong ? "refuted" : complete ? "supported" : "undecided"
    return (;event=pattern.event,contract.seal,boundary=string(pattern.boundary),status,end_status,
        observed,verdicts,uncovered)
end

# Sparse training starts with the colours for which the public archive
# contains a change. Every occurrence of those colours, including unchanged
# cells and entire unchanged frames, is then a constraint on the same rule.
const EFFECT_OFFSETS=((0,-1),(-1,0),(1,0),(0,1))
function effect_read(frame,x,y,port)
    dx,dy=EFFECT_OFFSETS[port]
    i,j=y+dy+1,x+dx+1
    return checkbounds(Bool,frame,i,j) ? Int(frame[i,j]) : -1
end

function effect_training_prefix(trials,input;invalid=())
    rows=NamedTuple[]
    ref=input.scope.before
    gap="start"
    for trial in Iterators.reverse(trials)
        s=trial.sample
        if s.event_id!=ref || !(1<=s.action<=6)
            gap="history_boundary"
            break
        end
        p=isnothing(trial.effects) ? nothing : trial.effects.pattern
        if isnothing(p) || p.event!=ref || p.before!=s.before_id || s.action!=trial.action["id"] ||
                s.event_id in invalid || s.before_id in invalid
            gap="unavailable_source"
            break
        end
        if p.boundary!=:continuous || isempty(p.windows) || size(s.before)!=input.scope.extent ||
                any(w->w.alignment!=:aligned || w.after_size!=input.scope.extent,p.windows)
            gap="unaligned"
            break
        end
        ref=s.before_id
        action_key(trial.action)==input.scope.command || continue
        push!(rows,(;s.event_id,s.before_id,s.before,views=effect_phase_views(p)))
    end
    return (;rows=reverse!(rows),gap)
end

function effect_training_cells(rows,phase)
    changes=Dict{Tuple{Int,Int},Set{Int}}()
    deltas=Dict{Pixel,Int}[]
    for (k,r) in pairs(rows)
        v=isnothing(phase.index) ? last(r.views) : r.views[phase.index+1]
        delta=effect_cell_changes(v.from_before)
        push!(deltas,delta)
        for ((x,y),value) in delta
            old=Int(r.before[y+1,x+1])
            push!(get!(Set{Int},changes,(old,value)),k)
        end
    end
    eligible=Set(old for ((old,_),ids) in changes if length(ids)>=2)
    # Only equal observed read vectors with the same answer can share a
    # constraint. Keep every source for later removal and revalidation.
    cells=Dict{Int,Vector{NamedTuple}}()
    seen=Dict{Tuple,Int}()
    read_count=0
    isempty(eligible) && return (;cells,read_count,proposed=length(changes))
    for (k,r) in pairs(rows)
        for loc in CartesianIndices(r.before)
            old=Int(r.before[loc])
            old in eligible || continue
            x,y=loc[2]-1,loc[1]-1
            values=ntuple(i->effect_read(r.before,x,y,i),length(EFFECT_OFFSETS))
            read_count+=length(values)
            value=get(deltas[k],(x,y),old)
            group=get!(Vector{NamedTuple},cells,old)
            index=get!(seen,(old,values,value),length(group)+1)
            if index>length(group)
                push!(group,(;summary=old,public_key=(r.before,x,y),values,answer=value,
                    origins=BitSet(),first=(k,x,y)))
            end
            push!(group[index].origins,k)
        end
    end
    return (;cells,read_count,proposed=length(changes))
end

function register_effect_task(rows,phase)
    (;cells,read_count,proposed)=effect_training_cells(rows,phase)
    ports=[(;cost=1) for _ in EFFECT_OFFSETS]
    rules=NamedTuple[]
    paths=NamedTuple[]
    for old in sort!(collect(keys(cells)))
        group=cells[old]
        proof=separate_readings(group,ports)
        witnesses=map(proof.witnesses) do w
            (;left=group[first(w.conflict)].first,right=group[last(w.conflict)].first,
                w.selected,w.cut,w.deletion)
        end
        push!(paths,(;old,status=string(proof.status),proof.selected,proof.work,witnesses,distinct=length(group)))
        proof.status==:solved || continue
        groups=Dict{Tuple,BitSet}()
        for row in group
            guard=Tuple(row.values[i] for i in proof.selected)
            union!(get!(BitSet,groups,(guard,row.answer)),row.origins)
        end
        for ((guard,value),sources) in sort!(collect(groups);by=first)
            length(sources)>=2 || continue
            push!(rules,(;old,ports=proof.selected,guard,value,sources=collect(sources)))
        end
    end
    return (;phase,paths,rules,read_count,proposed)
end

function freeze_effect_task(trials,prior,action;invalid=(),frozen=false)
    input=freeze_effect_input(prior,action)
    if frozen || input.scope.command[1]==7
        reason=frozen ? "frozen_without_published_method" : "isolated"
        return freeze_effect_contract(input,NamedTuple[];trace=(;reason))
    end
    (;rows,gap)=effect_training_prefix(trials,input;invalid)
    sources=[(;r.event_id,r.before_id) for r in rows]
    if length(rows)<2
        return freeze_effect_contract(input,NamedTuple[];trace=(;reason="need_repetition",gap,sources))
    end
    counts=unique(length(r.views) for r in rows)
    last_known=length(counts)==1 ? only(counts) : nothing
    phases=isnothing(last_known) ? [effect_phase()] : effect_phase.(0:last_known-1)
    tasks=[register_effect_task(rows,p) for p in phases]
    results=[evaluate_effect_task(input,t) for t in tasks]
    trace=(;reason="observational",gap,sources,tasks,reads=[r.reads for r in results])
    return freeze_effect_contract(input,[r.relation for r in results];end_count=last_known,trace)
end

function record_effect_task!(record,session,knowledge,entry,action;frozen=false)
    haskey(session,"action_effect_task_version") || return
    session["action_effect_task_version"]===ACTION_EFFECT_TASK_VERSION ||
        error("Unsupported action effect task")
    record["action_effect_task"]=freeze_effect_task(knowledge.trials,entry,action;
        invalid=knowledge.dependencies.invalid,frozen)
end

function check_effect_task_ticket(record,protocol)
    enabled=get(protocol,:action_effect_task_version,0)===ACTION_EFFECT_TASK_VERSION
    haskey(record,"action_effect_task")==enabled || error("Missing or unexpected action effect task")
    enabled || return
    task=record["action_effect_task"]
    task.scope.version===ACTION_EFFECT_TASK_VERSION && task.scope.before==record["before_ref"] &&
        task.scope.command==action_key(record["action"]) &&
        task.seal==semantic_hash(Base.structdiff(task,(;seal=nothing))) || error("Stale action effect task")
    return nothing
end
