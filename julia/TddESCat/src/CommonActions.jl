# The index is disposable. PublicTrial + ReceiptPattern (including raw
# image references) are the source of truth on recovery and withdrawal.
struct EvidenceRow
    change::Change
    frame::PublicImage
    menu::Vector{Int}
end

struct MotionRule
    command::Command
    sites::Vector{Address}
    members::Vector{Vector{Address}}
    map::PositionMap
    sources::Vector{Int}
    counts::Vector{BigInt}
    guard::Union{Nothing,NamedTuple}
    structure::NamedTuple
end

struct Signatures
    sites::Vector{Address}
    members::Vector{Vector{Address}}
    input::Vector{Int}
    output::Vector{Int}
    counts::Vector{BigInt}
end

Base.@kwdef mutable struct CommonHistory
    events::Vector{EvidenceRow}=EvidenceRow[]
    retrieval::SimilarityIndex=SimilarityIndex()
    leader::Dict{Address,Address}=Dict()
    pieces::Dict{Address,Vector{Address}}=Dict()
    commands::Dict{Command,Vector{Int}}=Dict()
    moved::Dict{Command,Set{Address}}=Dict()
    readers::Dict{Address,Set{Command}}=Dict()
    signatures::Dict{Command,Signatures}=Dict()
    rules::Dict{Command,MotionRule}=Dict()
    pending::Dict{Command,NamedTuple}=Dict()
    validated::Dict{Command,Int}=Dict()
    dirty::Set{Command}=Set()
    reports::Dict{Command,NamedTuple}=Dict()
    holding::Union{Nothing,NamedTuple}=nothing
    previous::Union{Nothing,PublicImage}=nothing
    # Derived only. A fresh changelog cannot inherit any prior binding.
    shared_scopes::Dict{Command,NamedTuple}=Dict()
    # Only materialise decompositions asked for by a later use. Their
    # lifetime is that of the evidence index, including invalidation.
    diagrams::Dict{Tuple{Int,Int,Int},EffectDiagram}=Dict()
    last::NamedTuple=(;)
end

function member_diagram(history::CommonHistory,i,phase=0;work=1024)
    get!(history.diagrams,(i,phase,work)) do
        e=history.events[i]
        factor_window(e.change,e.frame,phase;work).diagram
    end
end

const Neighbors=((-1,0),(1,0),(0,-1),(0,1))
pixel(frame,p)=Int(frame[p[2]+1,p[1]+1])
footprint(points)=[p.-first(points) for p in points]

include("MemberRelations.jl")

function motion_rule(prior,command,sites,members,mapping,sources,counts,guard)
    reusable=!isnothing(prior) && prior.members==members && prior.map.move==mapping.move &&
        length(prior.map.blocks)==length(mapping.blocks) &&
        all(a.sources==b.sources && a.targets==b.targets for (a,b) in zip(prior.map.blocks,mapping.blocks))
    certificate=reusable ? prior.structure : relation_transport(sites,members,mapping)
    MotionRule(command,sites,members,mapping,sources,counts,guard,certificate)
end

# An endpoint column only splits existing classes. Unchanged classes
# require no work. A newly active pixel could not have shared the whole
# past of a previously active one, even if the two have the same colour.
function split_piece!(history,points)
    remaining=Set(points)
    groups=Address[]
    while !isempty(remaining)
        seed=pop!(remaining)
        group=Address[seed]
        for point in group,delta in Neighbors
            near=point.+delta
            near in remaining || continue
            delete!(remaining,near)
            push!(group,near)
        end
        sort!(group)
        leader=first(group)
        for p in group
            history.leader[p]=leader
        end
        history.pieces[leader]=group
        push!(groups,leader)
    end
    sort!(groups)
end

function refine_members!(history,change)
    splits=NamedTuple[]
    old=Dict{Address,Dict{Int,Vector{Address}}}()
    new=Dict{Tuple{Int,Int},Vector{Address}}()
    moved=get!(Set{Address},history.moved,change.command)
    for (x,y,prior,value) in change.endpoint
        p=(x,y)
        if haskey(history.leader,p)
            part=get!(Dict{Int,Vector{Address}},old,history.leader[p])
            push!(get!(Vector{Address},part,value),p)
        else
            push!(get!(Vector{Address},new,(prior,value)),p)
        end
        push!(moved,p)
        push!(get!(Set{Command},history.readers,p),change.command)
    end
    for anchor in sort!(collect(keys(old)))
        part=old[anchor]
        group=history.pieces[anchor]
        length(part)==1 && length(only(values(part)))==length(group) && continue
        delete!(history.pieces,anchor)
        missing=setdiff(group,Iterators.flatten(values(part)))
        isempty(missing) || (part[-1]=missing)
        children=Address[]
        for points in values(part)
            append!(children,split_piece!(history,points))
        end
        union!(history.dirty,history.readers[anchor])
        push!(splits,(;parent=anchor,children=sort!(children),size=length(group)))
    end
    for points in values(new)
        split_piece!(history,points)
    end
    push!(history.dirty,change.command)
    splits
end

function initial_signatures(sites,members)
    shapes=Dict{Vector{Address},Int}()
    labels=[get!(shapes,footprint(group),length(shapes)+1) for group in members]
    Signatures(sites,members,labels,copy(labels),BigInt[])
end

function refine_motion!(signatures,event)
    (;sites,input,output,counts)=signatures
    written=Dict(r[1:2]=>r[4] for r in event.change.endpoint)
    prior=[pixel(event.frame,p) for p in sites]
    later=[get(written,p,value) for (p,value) in zip(sites,prior)]
    refine_signatures!(input,output,prior,later)
    blocks=signature_blocks(input,output)
    push!(counts,isnothing(blocks) ? big(0) :
        prod(b->factorial(big(length(b.sources))),blocks;init=big(1)))
end

# A mismatched readout can involve just one independent set of members.
# Close disagreements under incidence on BOTH sides, never keep only the
# convenient half of a disputed transfer. This leaves the rest composable.
function balanced_support(input,output)
    incidence=Dict{Int,Vector{Int}}()
    balance=Dict{Int,Int}()
    for i in eachindex(input)
        for (key,delta) in ((input[i],1),(output[i],-1))
            push!(get!(Vector{Int},incidence,key),i)
            balance[key]=get(balance,key,0)+delta
        end
    end
    queue=[k for (k,n) in balance if n!=0]
    dropped=Set(queue)
    for key in queue, i in incidence[key], other in (input[i],output[i])
        other in dropped && continue
        push!(dropped,other)
        push!(queue,other)
    end
    findall(k->k ∉ dropped,input)
end

# The precondition is fitted only after a failed re-read. Positions are
# selected from the training prefix. No future image, progress or result
# label is available to the evaluator.
function condition_values(history,index,frame,menu,points)
    previous=index>1 ? history.events[index-1].change : nothing
    prior=isnothing(previous) ? (0,-1,-1) : previous.command
    count=isnothing(previous) ? -1 : length(previous.endpoint)
    menu_code=sum(i->1<<i,menu;init=0)
    (prior...,count,menu_code,ntuple(i->i<=length(points) ? pixel(frame,points[i]) : -1,2)...)
end

function rule_error(rule,event)
    delta=Dict(r[1:2]=>r[4] for r in event.change.endpoint)
    for (i,j) in pairs(rule.map.move)
        for (source,target) in zip(rule.members[i],rule.members[j])
            value=pixel(event.frame,source)
            actual=get(delta,target,pixel(event.frame,target))
            value==actual || return (;source,target,value,actual)
        end
    end
    nothing
end

# A projected positive and negative may share a key only if both sets
# contain a single identical full row at that key. Such a row is unknown.
# Check this by grouping, without making all positive-negative pairs.
function grouped_cover(revision)
    positive,negative=revision.accepted,revision.rejected
    shared=count(in(positive),negative)
    function separates(mask)
        keys=Dict{NTuple{7,Int},NTuple{7,Int}}()
        collisions=Set{NTuple{7,Int}}()
        for row in positive
            key=project_readout(row,mask)
            haskey(keys,key) && push!(collisions,key)
            keys[key]=row
        end
        for row in negative
            key=project_readout(row,mask)
            key in collisions && return false
            haskey(keys,key) && keys[key]!=row && return false
        end
        true
    end
    mask=first(k for k in COVER_ORDER if separates(k))
    (mask,length(positive)*length(negative),shared)
end

function distinguish_condition(history,rule,indices)
    positives=Int[]
    negatives=Int[]
    for i in indices
        push!(isnothing(rule_error(rule,history.events[i])) ? positives : negatives,i)
    end
    (isempty(negatives) || isempty(positives)) && return nothing
    # Give preference to cheap pre-action pixels that distinguish as
    # many *still indistinguishable* conflicts as possible.
    frame=history.events[first(positives)].frame
    points=Address[]
    contrasts=NamedTuple[]
    function read(i)
        event=history.events[i]
        condition_values(history,i,event.frame,event.menu,points)
    end
    for _ in 1:2
        # Keep the established positive as the anchor while choosing
        # opponents on the minimal difference frontier. A later rival
        # does not, by itself, replace successful earlier bindings.
        bad=Set(read(i) for i in negatives)
        unresolved=findfirst(i->read(i) in bad,positives)
        isnothing(unresolved) && break
        positive=positives[unresolved]
        key=read(positive)
        rivals=filter(i->read(i)==key,negatives)
        features=edit_features(history.events[positive].change)
        frontier=comparable_frontiers(history.retrieval,features,rivals)
        nearest=first(frontier)
        negative=first(nearest.ids)
        pos=history.events[positive].frame
        push!(contrasts,(;positive,negative,nearest.scope,nearest.diff,
            eligible=length(rivals),tied=length(nearest.ids),minimal=length(frontier)))
        best=(0,0)
        chosen=nothing
        for col in axes(frame,2),row in axes(frame,1)
            differs(i)=history.events[i].frame[row,col]!=pos[row,col]
            score=(count(differs,rivals),count(differs,nearest.ids))
            if score>best
                best=score
                chosen=(col-1,row-1)
            end
            first(best)==length(rivals) && break
        end
        isnothing(chosen) && break
        push!(points,chosen)
    end
    revision=Revision()
    union!(revision.accepted,read.(positives))
    union!(revision.rejected,read.(negatives))
    solution=grouped_cover(revision)
    install_cover!(revision,solution)
    witnesses=NamedTuple[]
    for field in 1:7
        bit=1<<(field-1)
        iszero(revision.mask & bit) && continue
        reduced=revision.mask ⊻ bit
        rivals=Dict(project_readout(read(i),reduced)=>i for i in negatives)
        for i in positives
            k=get(rivals,project_readout(read(i),reduced),0)
            k==0 && continue
            project_readout(read(i),revision.mask)==project_readout(read(k),revision.mask) && continue
            push!(witnesses,(;field,positive=i,negative=k))
            break
        end
    end
    (;revision,points,positives,negatives,witnesses,contrasts,unresolved=last(solution))
end

function applicable_motion(history,rule,frame,menu)
    isempty(rule.map.move) && return false
    guard=rule.guard
    isnothing(guard) && return true
    row=condition_values(history,length(history.events)+1,frame,menu,guard.points)
    permits(guard.revision,row)
end

function evidence_counts(sites,members,history,indices)
    signatures=initial_signatures(sites,members)
    for i in indices
        refine_motion!(signatures,history.events[i])
    end
    signatures
end

function update_motion!(history,command)
    indices=history.commands[command]
    sites=sort!([p for p in history.moved[command] if history.leader[p]==p])
    members=[history.pieces[p] for p in sites]
    previous=get(history.signatures,command,nothing)
    incremental=!isnothing(previous) && previous.sites==sites && previous.members==members
    signatures=if incremental
        for n in length(previous.counts)+1:length(indices)
            refine_motion!(previous,history.events[indices[n]])
        end
        previous
    else
        evidence_counts(sites,members,history,indices)
    end
    history.signatures[command]=signatures
    active=balanced_support(signatures.input,signatures.output)
    rejected=length(sites)-length(active)
    prior=get(history.rules,command,nothing)
    correction=nothing
    if !isnothing(prior) && !isempty(prior.map.move)
        event=history.events[last(indices)]
        failure=rule_error(prior,event)
        if !isnothing(failure)
            correction=(;event=event.change.event,failure,previous=history.events[last(prior.sources)].change.event)
        end
    end
    rule=nothing
    if length(active)>=2 && length(indices)>=2
        subset=length(active)==length(sites) ? signatures :
            evidence_counts(sites[active],members[active],history,indices)
        blocks=signature_blocks(subset.input,subset.output)
        isnothing(blocks) && error("unclosed signature support")
        mapping=position_map(subset.sites,blocks)
        rule=motion_rule(prior,command,subset.sites,subset.members,mapping,copy(indices),copy(subset.counts),nothing)
    end
    if !isnothing(prior) && !isempty(prior.map.move) &&
        (isnothing(rule) || !issubset(prior.sites,rule.sites))
        # A failed hypothesis is local. Keep its complete support and
        # counterexamples even while its original motion is suspended.
        history.pending[command]=(;prior,indices=copy(indices))
    end
    if haskey(history.pending,command)
        old=history.pending[command].prior
        if !isnothing(rule) && issubset(old.sites,rule.sites)
            delete!(history.pending,command)
        elseif isnothing(rule)
            guard=distinguish_condition(history,old,indices)
            if !isnothing(guard) && length(guard.positives)>=2
                # A positive for the preferred map can refute *other*
                # edges of its old signature class. Repartition before
                # making a claim about all surviving correspondences.
                kept=evidence_counts(old.sites,old.members,history,guard.positives)
                blocks=signature_blocks(kept.input,kept.output)
                if !isnothing(blocks)
                    mapping=position_map(old.sites,blocks)
                    rule=motion_rule(prior,command,old.sites,old.members,mapping,guard.positives,kept.counts,guard)
                end
            end
        end
    end
    conflict=isnothing(rule) ? nothing : rule.structure.first_conflict
    isnothing(conflict) || (rule=nothing)
    if isnothing(rule)
        delete!(history.rules,command)
    else
        history.rules[command]=rule
    end
    history.reports[command]=(;command,observations=length(indices),members=length(sites),rejected,
        incremental,correction,conflict,matched=isnothing(rule) ? 0 : length(rule.sites),
        status=isnothing(rule) ? :unresolved : !isnothing(rule.guard) ? :conditional : rule.map.preference)
end

function intact_members(history,rule,frame,menu)
    first(rule.command) in menu || return false
    applicable_motion(history,rule,frame,menu) || return false
    all(group->get(history.pieces,first(group),nothing)==group &&
        all(p->pixel(frame,p)==pixel(frame,first(group)),group),rule.members)
end

function validate_before_update(history,event)
    key=event.change.command
    rule=get(history.rules,key,nothing)
    isnothing(rule) && return false
    intact_members(history,rule,event.frame,event.menu) || return false
    # A simultaneous hold (e.g. an empty action) does not by itself
    # demonstrate transfer. Require a novel, observable prediction.
    answers=consensus(rule.map,[pixel(event.frame,p) for p in rule.sites])
    any(isnothing,answers) && return false
    any(i->answers[i]!=pixel(event.frame,rule.sites[i]),eachindex(answers)) &&
        isnothing(rule_error(rule,event))
end

function same_motion(prior,rule)
    (isnothing(prior) || isnothing(rule)) && return false
    prior.members==rule.members && prior.map.move==rule.map.move || return false
    a,b=prior.guard,rule.guard
    (isnothing(a) || isnothing(b)) && return isnothing(a) && isnothing(b)
    a.points==b.points && a.negatives==b.negatives && a.revision.mask==b.revision.mask
end

function index_change!(history,change,frame;menu=Int[])
    if !isempty(history.events)
        last(history.events).change.event==change.before && frame==history.previous ||
            error("different middle image or predecessor")
    end
    if !isempty(change.endpoint)
        empty!(history.shared_scopes)
    elseif first(change.command)==6 && !isempty(history.shared_scopes)
        # A hold inside the projected support is a counterexample even if
        # the new guard retires this key before the next model request.
        _,x,y=change.command
        filter!(history.shared_scopes) do pair
            cells=last(pair).button
            !(any(p->p[1]==x,cells) && any(p->p[2]==y,cells))
        end
    end
    n=length(history.events)+1
    frontier=frontiers!(history.retrieval,change,n)
    # Retain all tied references. Expand the nearest representative of
    # each comparable class now, and keep the other programs demand-driven.
    comparisons=NamedTuple[]
    for (;scope,diff,ids) in frontier
        previous=history.events[last(ids)].change
        previous.event==change.before && continue # already handled by observe!
        program=common_program(previous,change,0)
        support=sum(p->length(p.bindings),program.programs;init=0)
        push!(comparisons,(;event=previous.event,scope,diff,references=collect(ids),
            support,left=length(program.prior),right=length(program.after),
            operations=[p.operation for p in program.programs]))
    end
    event=EvidenceRow(change,copy(frame),collect(menu))
    validated=validate_before_update(history,event)
    push!(history.events,event)
    push!(get!(Vector{Int},history.commands,change.command),n)
    splits=refine_members!(history,change)
    affected=sort!(collect(history.dirty))
    for command in affected
        prior=get(history.rules,command,nothing)
        update_motion!(history,command)
        if !same_motion(prior,get(history.rules,command,nothing))
            delete!(history.validated,command)
        elseif command==change.command && validated
            history.validated[command]=n
        end
    end
    empty!(history.dirty)
    history.previous=write_edits!(copy(frame),change.endpoint)
    history.last=(;comparisons,splits,affected=[history.reports[key] for key in affected],
        candidates=n-1,frontier=sum(r->length(r.ids),frontier;init=0),
        regions=length(history.pieces),active=length(history.leader))
end

function motion_record(history,rule)
    (;command,sites,members,map,sources,counts,guard)=rule
    source_ids(ids)=[history.events[i].change.event for i in ids]
    condition=isnothing(guard) ? nothing :
        (;guard.points,guard.revision.mask,guard.unresolved,
            accepted=source_ids(guard.positives),rejected=source_ids(guard.negatives),
            contrasts=[merge(w,(;positive=history.events[w.positive].change.event,
                negative=history.events[w.negative].change.event)) for w in guard.contrasts],
            deletion=[(;w.field,positive=history.events[w.positive].change.event,
                negative=history.events[w.negative].change.event) for w in guard.witnesses])
    (;command,sites,members,rule.structure,sources=source_ids(sources),condition,counts=string.(counts),
        alternatives=string(map.alternatives),map.move,map.cycles,map.cost,map.preference,
        blocks=[(;b.sources,b.targets) for b in map.blocks])
end

function common_model(history,frame,menu;include_ties=false,bindings=nothing,delayed=false)
    rules=MotionRule[]
    for key in sort!(collect(keys(history.rules)))
        first(key) in menu || continue
        isnothing(bindings) || key in bindings || continue
        rule=history.rules[key]
        if !applicable_motion(history,rule,frame,menu)
            tentative=include_ties && isnothing(rule.guard) && isempty(rule.map.move)
            later=delayed && !isnothing(rule.guard) && !isempty(rule.map.move)
            tentative || later || continue
        end
        all(group->all(p->pixel(frame,p)==pixel(frame,first(group)),group),rule.members) || continue
        push!(rules,rule)
    end
    # A shared address has one footprint on this prefix. A pending older
    # grouping has no authority to overwrite the current one.
    points=Dict{Address,Vector{Address}}()
    filter!(rules) do rule
        all(group->get(history.pieces,first(group),nothing)==group,rule.members) || return false
        for (site,group) in zip(rule.sites,rule.members)
            points[site]=group
        end
        true
    end
    common_action_domain(rules,points)
end

function common_action_domain(rules,points)
    sites=sort!(collect(keys(points)))
    labels=Dict(p=>i for (i,p) in pairs(sites))
    maps=PositionMap[]
    for rule in rules
        ids=[labels[p] for p in rule.sites]
        blocks=[MatchBlock(ids[b.sources],ids[b.targets]) for b in rule.map.blocks]
        move=collect(eachindex(sites))
        if !isempty(rule.map.move)
            move[ids]=ids[rule.map.move]
        else
            empty!(move)
        end
        push!(maps,PositionMap(blocks,rule.map.alternatives,move,directed_cycles(move),
                               rule.map.cost,rule.map.preference))
    end
    (;sites,members=[points[p] for p in sites],rules,maps)
end

# A residual extrapolator has its own domain. Learn a contiguous erosion
# with either axis and direction, and include every witnessed hold.
function residual_series(history,model)
    support=Set(p for group in model.members for p in group)
    indices=sort!(unique!([i for rule in model.rules for i in rule.sources]))
    rows=Vector{Edit}[]
    for i in indices
        change=history.events[i].change
        push!(rows,[e for e in change.endpoint if e[1:2] ∉ support])
    end
    all(isempty,rows) && return (;mode=:hold,indices)
    literal=[e for row in rows for e in row]
    origin=first(literal)
    all(e->e[3:4]==origin[3:4],literal) || return (;mode=:unknown,indices)
    for axis in 1:2
        other=3-axis
        all(e->e[other]==origin[other],literal) || continue
        for direction in (1,-1)
            ordered=[e[axis] for row in rows for e in (direction==1 ? row : reverse(row))]
            length(ordered)>=2 && all(==(direction),diff(ordered)) || continue
            return (;mode=:advance,indices,axis,direction,fixed=origin[other],prior=origin[3],
                value=origin[4],next=last(ordered)+direction,counts=length.(rows))
        end
    end
    (;mode=:unknown,indices)
end

function rewind_residual(series)
    series.mode==:advance || return series
    fit=fitted_increment(series.counts)
    isnothing(fit) && return (;mode=:unknown,series.indices)
    merge(series,(;fit,next=series.next-series.direction*sum(series.counts),counts=Int[]))
end

function next_residual!(frame,series,counts,cursor,support)
    series.mode==:hold && return :hold
    series.mode==:advance || return :unknown
    delta=if hasproperty(series,:fit)
        floor(Int,series.fit.slope*(length(counts)+1)+series.fit.phase)-sum(counts)
    else
        inferred_increment(counts)
    end
    isnothing(delta) && return :unknown
    points=Address[]
    for i in 0:delta-1
        coordinate=cursor[]+series.direction*i
        p=series.axis==1 ? (coordinate,series.fixed) : (series.fixed,coordinate)
        checkbounds(Bool,frame,p[2]+1,p[1]+1) && p ∉ support && pixel(frame,p)==series.prior ||
            return :unknown
        push!(points,p)
    end
    for (x,y) in points
        frame[y+1,x+1]=series.value
    end
    cursor[]+=series.direction*delta
    push!(counts,delta)
    delta>0 ? :advance : :hold
end

function concretize!(screen,reference,members,source)
    for (i,j) in pairs(source)
        for (target,origin) in zip(members[i],members[j])
            screen[target[2]+1,target[1]+1]=pixel(reference,origin)
        end
    end
    screen
end

# Compose sources in reverse lookup order. Reconstruct every prefix from
# the *same* reference, never from an intervening public response.
function freeze_path(history,model,reference,path;residual=residual_series(history,model))
    source=collect(eachindex(model.sites))
    screen=copy(reference)
    counts=copy(get(residual,:counts,Int[]))
    cursor=Ref(get(residual,:next,0))
    support=Set(p for group in model.members for p in group)
    forecasts=NamedTuple[]
    known=true
    for key in path
        law=model.rules[key]
        move=model.maps[key].move
        isempty(move) && throw(ArgumentError("cannot select an unresolved correspondence"))
        previous=copy(screen)
        source=source[invperm(move)]
        concretize!(screen,reference,model.members,source)
        side=known ? next_residual!(screen,residual,counts,cursor,support) : :unknown
        known &= side!=:unknown
        push!(forecasts,(;law.command,source,side,
            values=[pixel(reference,model.sites[i]) for i in source],
            writes=edits(previous,screen)))
    end
    forecasts
end

function common_forecast(history,frame,command,menu;prefer=false)
    rule=get(history.rules,command,nothing)
    isnothing(rule) && return nothing
    model=common_model(history,frame,menu;include_ties=true)
    i=findfirst(r->r.command==command,model.rules)
    isnothing(i) && return nothing
    colors=[pixel(frame,p) for p in rule.sites]
    answers=consensus(rule.map,colors)
    writes=Edit[]
    suppressed=Address[]
    assumed=Address[]
    for (j,group) in pairs(rule.members)
        value=answers[j]
        if isnothing(value) && prefer && !isempty(rule.map.move)
            value=colors[findfirst(==(j),rule.map.move)]
            append!(assumed,group)
        end
        if isnothing(value)
            append!(suppressed,group)
            continue
        end
        for p in group
            prior=pixel(frame,p)
            prior==value || push!(writes,(p...,prior,value))
        end
    end
    witness=get(history.validated,command,nothing)
    validation=isnothing(witness) ? nothing : history.events[witness].change.event
    support=Set(p for group in rule.members for p in group)
    outside=maximum(i->count(e->e[1:2] ∉ support,history.events[i].change.endpoint),rule.sources)
    # A conditional motion already has real counterexamples. Even a
    # separating precondition need not extend to unseen occupancies.
    # Keep such a prediction testable without merging it into the baseline.
    seen_input=isnothing(rule.guard) ? nothing : any(rule.sources) do t
        all(i->pixel(history.events[t].frame,rule.sites[i])==colors[i],eachindex(colors))
    end
    (;rule=motion_record(history,rule),writes=sort!(writes),suppressed,assumed,validation,outside,seen_input)
end

function joint_prediction(base,common)
    isnothing(common) && return :no_motion
    base.recurrent && return :recurrent
    isnothing(common.validation) && return :awaiting_validation
    common.seen_input===false && return :novel_conditional_input
    # Joining two different explanations is a separate hypothesis. If
    # they disagree on a value or together imply more external writes
    # than ever witnessed, settle both individually, without splicing.
    region=Set(p for group in common.rule.members for p in group)
    unknown=Set(common.suppressed)
    values=Dict(e[1:2]=>e[4] for e in common.writes)
    outside=0
    for (phase,x,y,prior,value) in base.edits
        phase==0 || continue
        p=(x,y)
        if p ∉ region
            outside+=1
        elseif p ∉ unknown && get(values,p,prior)!=value
            return :conflicting_read
        end
    end
    outside>common.outside ? :unseen_joint_extent : :compatible
end

function apply_common(base,common;decision=joint_prediction(base,common))
    decision==:compatible || return base
    edits=union(base.edits,[(0,e...) for e in common.writes])
    count_net=count(e->first(e)==0,edits)
    reads=union(base.reads,common.rule.sources)
    isnothing(common.rule.condition) || union!(reads,common.rule.condition.rejected)
    merge(base,(;edits=sort!(edits),predicted=count_net,
        expects_empty=base.expects_empty && count_net==0,reads=sort!(reads)))
end

function settle_motion(common,prior,frames)
    isnothing(common) && return nothing
    writes=Dict(e[1:2]=>e[4] for e in common.writes)
    unknown=Set(common.suppressed)
    predicted=copy(prior)
    write_edits!(predicted,common.writes)
    members=Set(p for group in common.rule.members for p in group)
    function check(frame)
        size(prior)==size(frame) || return (;status=:incomparable)
        missed=0
        wrong=0
        held=0
        first_error=nothing
        for p in sort!(collect(members))
            p in unknown && continue
            value=pixel(predicted,p)
            actual=pixel(frame,p)
            if actual!=value
                wrong+=haskey(writes,p)
                missed+=!haskey(writes,p)
                isnothing(first_error) && (first_error=(;p,value,actual))
            else
                held+=!haskey(writes,p)
            end
        end
        structure=inspect_relations(common.rule.members,frame)
        structure.rows==common.rule.structure.rows || error("member domain changed after commitment")
        (;status=:compared,wrong,missed,held,first_error,structure,
            correct=length(writes)-wrong,unknown=length(unknown),
            outside=count(e->e[1:2] ∉ members,edits(prior,frame)))
    end
    (;members=length(members),frames=check.(frames))
end
