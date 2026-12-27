# Observational hypotheses for the next FINAL public image. Never a
# control grant. The primitive programs are proposed from actual edits and
# rebound on current components. Preserve every earlier counterexample.
const RESPONSE_OPERATOR_VERSION=50
const ResponseBox=NTuple{5,Int} # screen x, y, width, height, colour
const ResponseWrite=NTuple{4,Int} # x, y, old, new

function response_rectangles(frame)
    boxes=ResponseBox[]
    for cells in color_components(frame).groups
        a,b=extrema(first,cells)
        c,d=extrema(t->t[2],cells)
        length(cells)==(b-a+1)*(d-c+1) || continue
        push!(boxes,(a,c,b-a+1,d-c+1,Int(first(cells)[3])))
    end
    return sort!(boxes)
end

function response_edits(before,after)
    writes=ResponseWrite[]
    for x in axes(before,2),y in axes(before,1)
        before[y,x]==after[y,x] && continue
        push!(writes,(x-1,y-1,Int(before[y,x]),Int(after[y,x])))
    end
    return writes
end

function response_rect_value(frame,x,y,w,h)
    0<=x && 0<=y && y+h<=size(frame,1) && x+w<=size(frame,2) || return nothing
    v=frame[y+1,x+1]
    all(==(v),@view(frame[y+1:y+h,x+1:x+w])) || return nothing
    return Int(v)
end

function response_role_index(boxes)
    roles=Dict{NTuple{3,Int},Union{Nothing,ResponseBox}}()
    for box in boxes
        key=box[3:5]
        roles[key]=haskey(roles,key) ? nothing : box
    end
    return roles
end

function response_box_writes!(writes,frame,box,color)
    x,y,w,h=box
    for u in x:x+w-1,v in y:y+h-1
        old=Int(frame[v+1,u+1])
        old==color || push!(writes,(u,v,old,color))
    end
end

# A strip is defined by an unchanged far edge and cross-section. Infer
# both axes and both signs from the two public components. Do not assign
# a resource or a causal interpretation to an eroding rectangle.
function eroded_strips(before,after,post)
    edges=response_faces(after)
    rules=NamedTuple[]
    for b in before,k in 1:4
        a=get(edges,response_face(b,k),nothing)
        isnothing(a) && continue
        axis=k<=2 ? 3 : 4
        n=b[axis]-a[axis]
        n>0 || continue
        strip=strip_box(b,k,n)
        value=response_rect_value(post,strip...)
        isnothing(value) || value==b[5] || push!(rules,(;b,k,n,value))
    end
    return rules
end

function strip_box(b,k,n)
    x,y,w,h=b
    return k==1 ? (x,y,n,h) : k==2 ? (x+w-n,y,n,h) :
        k==3 ? (x,y,w,n) : (x,y+h-n,w,n)
end

function strip_match(old,now,k)
    x,y,w,h,c=old
    i,j,u,v,d=now
    return c==d && (k<=2 ? y==j && h==v && (k==1 ? x+w==i+u : x==i) :
        x==i && w==u && (k==3 ? y+h==j+v : y==j))
end

# Infer candidate permutations from adjacency, without assuming which
# direction a command means. A tie branches, it never selects an arbitrary
# neighbour. Sort each axis once to avoid generating all component pairs.
function response_cycles(pre,post)
    unchanged=Set(b[1:4] for b in post)
    bysize=Dict{Pixel,Vector{Pixel}}()
    for (x,y,w,h,c) in pre
        (x,y,w,h) in unchanged || continue
        push!(get!(Vector{Pixel},bysize,(w,h)),(x,y))
    end
    cycles=NamedTuple[]
    for shape in sort!(collect(keys(bysize)))
        anchors=bysize[shape]
        length(anchors)>=4 || continue
        edges=Tuple{Pixel,Pixel,Int}[]
        for axis in 1:2
            line=sort(anchors;by=p->(p[3-axis],p[axis]))
            for i in 2:length(line)
                a,b=line[i-1],line[i]
                a[3-axis]==b[3-axis] && push!(edges,(a,b,b[axis]-a[axis]))
            end
        end
        isempty(edges) && continue
        gap=minimum(last,edges)
        neighbours=Dict{Pixel,Vector{Pixel}}()
        for (a,b,d) in edges
            d==gap || continue
            push!(get!(Vector{Pixel},neighbours,a),b)
            push!(get!(Vector{Pixel},neighbours,b),a)
        end
        seen=Set{Pixel}()
        for start in sort!(collect(keys(neighbours)))
            start in seen && continue
            todo=Pixel[start]
            push!(seen,start)
            for p in todo,other in neighbours[p]
                other in seen && continue
                push!(seen,other)
                push!(todo,other)
            end
            all(p->length(neighbours[p])==2,todo) || continue
            ring=Pixel[start,minimum(neighbours[start])]
            while length(ring)<length(todo)
                a,b=neighbours[last(ring)]
                push!(ring,ring[end-1]==a ? b : a)
            end
            push!(cycles,(;shape,ring))
        end
    end
    return cycles
end

function response_sources(trials,ref,command;all_commands=false)
    ids=Int[]
    1<=command[1]<=6 || return ids
    for i in reverse(eachindex(trials))
        trial=trials[i]
        sample=trial.sample
        sample.event_id==ref && 1<=sample.action<=6 || break
        pattern=isnothing(trial.effects) ? nothing : trial.effects.pattern
        (!isnothing(pattern) && (pattern.boundary!=:continuous ||
            any(w->w.alignment!=:aligned,pattern.windows))) && break
        size(sample.before)==size(sample.after) || break
        (all_commands || action_key(trial.action)==command) && push!(ids,i)
        ref=sample.before_id
    end
    return reverse!(ids)
end

# Bounded diagnostic. Select only an already issued click in the continuous
# public prefix. Its position, raw image, clock and all other uses stay intact.
function click_withdrawal(trials,before,sequence)
    isnothing(sequence) && return ()
    suffix="-"*command_id(sequence)
    ids=response_sources(trials,before,(6,-1,-1);all_commands=true)
    for i in ids
        sample=trials[i].sample
        if sample.action==6 && endswith(sample.event_id,suffix)
            return (sample.event_id,)
        end
    end
    return ()
end

# A live run owns this index. Entries are keyed by the identity of retained,
# immutable public frames. A replay can reconstruct it from scratch.
function response_index!(index,frame)
    return get!(index,frame) do
        boxes=response_rectangles(frame)
        (;boxes,roles=response_role_index(boxes),faces=response_faces(boxes),transitions=IdDict(),
            spatial=Dict{Symbol,Any}(),bindings=Dict{Any,Any}())
    end
end

function response_examples(trials,ids,index)
    return map(ids) do i
        s=trials[i].sample
        pre=response_index!(index,s.before)
        post=response_index!(index,s.after)
        (;s.event_id,s.before,s.after,pre=pre.boxes,post=post.boxes,roles=pre.roles,later=post.roles)
    end
end

# Identify the actual pre-occlusion colours from the continuous public
# suffix. A prior role template by itself is not a record of those colours.
function response_underlay(trials,ref,b,index,role)
    x,y,w,h,c=b
    for t in Iterators.reverse(trials)
        s=t.sample
        s.event_id==ref && 1<=s.action<=6 && size(s.after)==size(s.before) || break
        pat=isnothing(t.effects) ? nothing : t.effects.pattern
        !isnothing(pat) && (pat.boundary!=:continuous || any(v->v.alignment!=:aligned,pat.windows)) && break
        response_rect_value(s.after,x,y,w,h)==c || break
        ref=s.before_id
        field=@view s.before[y+1:y+h,x+1:x+w]
        all(==(c),field) && continue
        any(==(c),field) && break
        prior=get(response_index!(index,s.before).roles,role,nothing)
        isnothing(prior) && break
        return (;source=s.event_id,field)
    end
    return nothing
end

# Only the difference between the two supports reveals background.
# For an overlapping axial move it is one strip. A diagonal overlap needs
# two strips and a compatible joint underlay, which this program cannot bind.
function response_vacated(b,shift)
    dx,dy=shift
    abs(dx)>=b[3] || abs(dy)>=b[4] || begin
        iszero(dx)==iszero(dy) && return nothing
        k=dx>0 ? 1 : dx<0 ? 2 : dy>0 ? 3 : 4
        return strip_box(b,k,abs(dx)+abs(dy))
    end
    return b[1:4]
end

# Partition the candidate role by the actual input at its destination.
# Recognize a negative outcome only if the same bound role was observed
# to stay. Record absent or ambiguous roles separately.
function response_motion(examples,trials,ref,frame,roles,key,shift,index)
    b=roles[key]
    x,y,w,h,c=b
    free=response_vacated(b,shift)
    isnothing(free) && return nothing
    dx,dy=shift
    u,v=x+dx,y+dy
    0<=u && u+w<=size(frame,2) && 0<=v && v+h<=size(frame,1) || return nothing
    function contact(f,r)
        i,j=r[1]+dx,r[2]+dy
        0<=i && i+w<=size(f,2) && 0<=j && j+h<=size(f,1) || return nothing
        return vec(copy(@view f[j+1:j+h,i+1:i+w]))
    end
    site=contact(frame,b)
    support=String[]
    stopped=String[]
    unknown=String[]
    disagreement=false
    modes=Set{String}()
    colors=Set{Int}()
    for a in examples
        prior=get(a.roles,key,nothing)
        after=get(a.later,key,nothing)
        if isnothing(prior) || isnothing(after)
            push!(unknown,a.event_id)
            !isnothing(prior) && contact(a.before,prior)==site && push!(modes,"unknown")
            continue
        end
        delta=after[1:2].-prior[1:2]
        if delta==shift
            push!(support,a.event_id)
            contact(a.before,prior)==site && push!(modes,"move")
            value=response_rect_value(a.after,response_vacated(prior,shift)...)
            isnothing(value) || push!(colors,value)
        elseif delta==(0,0)
            push!(stopped,a.event_id)
            contact(a.before,prior)==site && push!(modes,"hold")
        else
            disagreement=true
            contact(a.before,prior)==site && push!(modes,"unknown")
        end
    end
    isempty(support) && return nothing
    # Do not extrapolate a contradicted shift over a new contact class.
    mode="move"
    if !isempty(stopped) || disagreement
        mode=length(modes)==1 ? only(modes) : "unknown"
    end
    writes=ResponseWrite[]
    underlay=nothing
    if mode=="move"
        coverage=response_underlay(trials,ref,(free...,c),index,key)
        if isnothing(coverage)
            # Use a uniform, witnessed reveal as a testable prediction only.
            length(colors)==1 || return nothing
            response_box_writes!(writes,frame,free,only(colors))
        else
            underlay=coverage.source
            for i in 1:free[3],j in 1:free[4]
                push!(writes,(free[1]+i-1,free[2]+j-1,c,Int(coverage.field[j,i])))
            end
        end
        response_box_writes!(writes,frame,(u,v,w,h),c)
    end
    return (;kind="translation",box=b,shift,mode,underlay,support,stopped,unknown,writes)
end

# A port program maps two reads to one output. A one-read leaf has no
# dependence on the sibling. A collision on both keys rejects the program.
function slot_dictionary(call)
    values=Dict{Tuple{Int,Union{Nothing,Int}},Int}()
    for (a,b,y) in zip(call.first,call.secondaries,call.targets)
        get!(values,(a,b),y)==y || return nothing
    end
    return values
end

function read_slot_dictionary(values,first,second;trace=nothing,source=nothing)
    isnothing(values) && return nothing
    result=Int[]
    secondary=Int[]
    for (i,x) in enumerate(first)
        value=get(values,(x,nothing),nothing)
        if isnothing(value)
            push!(secondary,i)
            value=get(values,(x,second(i)),nothing)
            if isnothing(value)
                isnothing(trace) || push!(trace,(;source,through=i,secondary,stop="absent_pair"))
                return nothing
            end
        end
        push!(result,value)
    end
    isnothing(trace) || push!(trace,(;source,through=length(result),secondary,stop="complete"))
    return (;result,secondary)
end

function slot_reads(frame,ring,offset)
    n=length(ring)
    function at(i)
        x,y=ring[mod1(i+offset,n)]
        return Int(frame[y+1,x+1])
    end
    return at
end

function slot_call(a,ring,direction,swap)
    target=map(slot_reads(a.after,ring,0),eachindex(ring))
    first=map(slot_reads(a.before,ring,swap ? direction : 0),eachindex(ring))
    return observe_reads(first,target,slot_reads(a.before,ring,swap ? 0 : direction))
end

# Competing equality programs remain visible. Admit a program only when
# independently equivalent to the read contract on all equality types.
function slot_route(a,ring,direction)
    call=slot_call(a,ring,direction,false)
    paired=slot_call(a,ring,direction,true)
    model=learn_read_relation((call,paired))
    count_work!("operator_relation_masks",model.proof.checks)
    count_work!("operator_relation_pairs",model.proof.inspected)
    count_work!("operator_relation_reused",model.proof.reused)
    passing=filter(p->certified_collision(merge(model,(minimal=[p],))),model.minimal)
    known=Tuple{Int,Int}[(v,y) for (v,y) in zip(call.secondaries,call.targets) if !isnothing(v)]
    hidden=findall(!,call.paid)
    plan=length(passing)==1 ? reread_plan(known,length(hidden),length(known)) : nothing
    order=reread_decision(i->call.targets[hidden[i]],plan)
    return (;training=a.event_id,paid=findall(call.paid),other=findall(paired.paid),
        search=model.proof,alternatives=model.minimal,certified=length(passing)==1 ? only(passing).mask : nothing,plan,order)
end

function slot_evaluation(call,rows,ring,direction,frame,swap)
    values=slot_dictionary(call)
    reads=NamedTuple[]
    function lookup(im,source)
        h=slot_reads(im,ring,swap ? direction : 0)
        return read_slot_dictionary(values,(h(i) for i in eachindex(ring)),
            slot_reads(im,ring,swap ? 0 : direction);trace=reads,source)
    end
    result=lookup(frame,nothing)
    status=isnothing(values) ? "collision" : isnothing(result) ? "new_input" : "fitted"
    if !isnothing(result)
        for a in @view(rows[1:end-1])
            old=lookup(a.before,a.event_id)
            if isnothing(old) || old.result!=map(slot_reads(a.after,ring,0),eachindex(ring))
                status="history_conflict"
                break
            end
        end
    end
    return (;status,result,reads)
end

# Training and routing use only completed examples. The proposed order
# is frozen BEFORE reading the next historical table. The dispatch itself
# has no access to its own targets. A paired reconstruction is a separate
# cost, never treated as a saved read or a second intervention.
function fit_slot_direction(rows,ring,direction,frame;route=true,protect_order=true)
    previous=length(rows)>1 ? rows[end-1] : nothing
    proposal=isnothing(previous) ? nothing : slot_route(previous,ring,direction)
    swap=route && !isnothing(proposal) && !isnothing(proposal.order) && proposal.order.swap===true
    lastrow=last(rows)
    call=slot_call(lastrow,ring,direction,swap)
    primary=slot_evaluation(call,rows,ring,direction,frame,swap)
    count_work!("operator_training_second",count(call.paid))
    count_work!("operator_training_first",length(call.first))
    count_work!("operator_route_swaps",Int(swap))
    # A functional dependency on the historical pair does not imply
    # identical extrapolation when the current pair has never occurred.
    compared=slot_call(lastrow,ring,direction,!swap)
    paired=slot_evaluation(compared,rows,ring,direction,frame,!swap)
    count_work!("operator_paired_first",length(compared.first))
    count_work!("operator_paired_second",count(compared.paid))
    (primary.status=="collision")== (paired.status=="collision") ||
        error("Order changed a functional dependency")
    conflict=primary.status==paired.status=="fitted" && primary.result.result!=paired.result.result
    paid=findall(call.paid)
    paired_paid=findall(compared.paid)
    if !protect_order
        # Used only when reconstructing pre-45 public dispatches.
        status=conflict ? "order_conflict" : primary.status
        return (;direction,proposal,swap,training=lastrow.event_id,paid,paired_paid,
            status,primary.result,primary.reads,paired)
    end
    # Physical execution order determines work. Logical orientation owns
    # the frozen domain, historical proof, abstentions and prediction.
    reference,other=swap ? (paired,primary) : (primary,paired)
    bound=reference.status=="fitted"
    alternative=other.status=="fitted"
    kind=bound ? (alternative ? (conflict ? "different" : "same") : "reference_only") :
        (alternative ? "alternative_only" : "neither")
    status=conflict ? "order_conflict" : reference.status
    cost(r)=(;first=sum(x->x.through,r.reads;init=0),second=sum(x->length(x.secondary),r.reads;init=0))
    order_check=(;kind,reference=reference.status,primary_lookup=cost(primary),paired_lookup=cost(paired))
    count_work!("operator_order_"*kind)
    count_work!("operator_lookup_first",order_check.primary_lookup.first+order_check.paired_lookup.first)
    count_work!("operator_lookup_second",order_check.primary_lookup.second+order_check.paired_lookup.second)
    return (;direction,proposal,swap,training=lastrow.event_id,paid,paired_paid,
        status,reference.result,reference.reads,paired=other,order_check)
end

function cycle_programs(examples,frame,boxes;route=true,protect_order=true)
    lastrow=last(examples)
    current=Set(b[1:4] for b in boxes)
    candidates=NamedTuple[]
    for (;shape,ring) in response_cycles(lastrow.pre,lastrow.post)
        all(p->(p...,shape...) in current,ring) || continue
        any(p->lastrow.before[p[2]+1,p[1]+1]!=lastrow.after[p[2]+1,p[1]+1],ring) || continue
        rows=filter(examples) do a
            all(p->!isnothing(response_rect_value(a.before,p...,shape...)) &&
                !isnothing(response_rect_value(a.after,p...,shape...)),ring)
        end
        attempts=[fit_slot_direction(rows,ring,d,frame;route,protect_order) for d in (-1,1)]
        outcomes=unique([a.result.result for a in attempts if a.status=="fitted"])
        mode=length(outcomes)==1 && all(a->a.status!="order_conflict",attempts) ? "copy" : "unknown"
        writes=ResponseWrite[]
        if mode=="copy"
            for (p,c) in zip(ring,only(outcomes))
                response_box_writes!(writes,frame,(p...,shape...),c)
            end
        end
        push!(candidates,(;kind="cycle",shape,ring,mode,attempts,writes))
    end
    return candidates
end

function operator_parts(examples,frame,trials,before,index;route=true,protect_order=true)
    (;boxes,roles)=response_index!(index,frame)
    parts=cycle_programs(examples,frame,boxes;route,protect_order)
    # A stable slot permutation has a different binding from moving a
    # unique rectangle. Do not reinterpret one of its colours as a mover.
    slots=Set((p...,part.shape...) for part in parts for p in part.ring)
    source=last(examples)
    for r in eroded_strips(source.pre,source.post,source.after)
        matches=[b for b in boxes if strip_match(r.b,b,r.k)]
        length(matches)==1 || continue
        box=only(matches)
        box[r.k<=2 ? 3 : 4]>=r.n || continue
        writes=ResponseWrite[]
        response_box_writes!(writes,frame,strip_box(box,r.k,r.n),r.value)
        push!(parts,(;kind="strip",box,edge=r.k,size=r.n,color=r.value,mode="advance",writes))
    end
    done=Set{NTuple{3,Int}}()
    for a in Iterators.reverse(examples),key in sort!(collect(keys(a.roles)))
        key in done && continue
        pre,post,now=a.roles[key],get(a.later,key,nothing),get(roles,key,nothing)
        any(isnothing,(pre,post,now)) && continue
        pre[1:4] in slots && continue
        shift=post[1:2].-pre[1:2]
        isnothing(response_vacated(pre,shift)) && continue
        push!(done,key)
        part=response_motion(examples,trials,before,frame,roles,key,shift,index)
        isnothing(part) || push!(parts,part)
    end
    return parts
end

include("PulseProbes.jl")
include("GuideTransfer.jl")
include("RepaintTransfer.jl")
include("ResponseClocks.jl")
include("TimingOrigins.jl")
include("TimingEffects.jl")
include("TimingProbes.jl")
include("StrokeClocks.jl")
include("ResponseComposites.jl")
include("MotionCompanions.jl")
include("PermutationEffects.jl")
include("PlacementEffects.jl")
include("PlacementProbes.jl")
include("ReversibleEffects.jl")
include("ContactGuards.jl")
include("MotionFrontier.jl")
include("FormProbes.jl")
include("SweepProbes.jl")
include("OperatorMonitor.jl")
include("ClickDomains.jl")

function freeze_response_operator(trials,before,frame,action;route=true,protect_order=true,contacts=true,complete_contacts=true,companions=true,rank_duration=true,repaint=true,shared_clock=true,reversible=true,placement=true,domains=true,domain_excluded=(),previous_repaint=nothing,index=IdDict(),operator_version=RESPONSE_OPERATOR_VERSION,timing=nothing,initial_reader=nothing)
    command=action_key(action)
    prefix=response_sources(trials,before,command;all_commands=true)
    ids=filter(i->action_key(trials[i].action)==command,prefix)
    examples=response_examples(trials,ids,index)
    parts=isempty(ids) ? NamedTuple[] : operator_parts(examples,frame,trials,before,index;route,protect_order)
    if isempty(parts) && !isempty(ids) && all(a->a.before==a.after && a.before==frame,examples)
        push!(parts,(kind="same_image",mode="hold",writes=ResponseWrite[]))
    end
    rows=response_timeline(trials,prefix,index)
    original=isnothing(timing) ? nothing : copy(parts)
    (;scope,phase)=transfer_response!(parts,rows,frame,command,index;rank_duration,legacy_scope=!domains || !isempty(ids))
    if !isnothing(timing)
        clocks=filter(p->p.kind=="clock",parts)
        contract=freeze_timing_effects(trials,prefix,rows,frame,before,command,index,original,clocks)
        if !isnothing(initial_reader)
            initial=isempty(prefix) ? nothing : initial_reader(trials[first(prefix)].sample)
            contract=merge(contract,(;initial))
        end
        timing[]=contract
    end
    operator_version in (49,RESPONSE_OPERATOR_VERSION) || error("Unsupported response operator")
    rigid_programs!(parts,rows,frame,command,index;member_evidence=operator_version>=50)
    evidence=permutation_response!(parts,rows,frame,command,index;rank_duration,shared_clock)
    if !isnothing(evidence)
        scope=evidence
        phase=nothing
    end
    if repaint && command[1]==6
        lookup=isnothing(previous_repaint) || isempty(ids) ? nothing :
            ()->previous_repaint(trials[first(prefix)].sample.before_id)
        witnesses=repaint_response!(parts,rows,frame,command,index;fresh=isempty(ids),lookup)
        if !isnothing(witnesses)
            scope=witnesses
            phase=nothing
        end
    end
    if reversible && !isempty(ids) && isnothing(phase)
        witnesses=reversible_response!(parts,rows,frame,command)
        isnothing(witnesses) && (witnesses=selected_inverse!(parts,rows,frame,command,index))
        isnothing(witnesses) || (scope=witnesses)
    end
    if placement && command[1]==6 && isnothing(phase)
        witnesses=placement_response!(parts,rows,frame,command,index)
        isnothing(witnesses) || (scope=witnesses)
    end
    contact=contacts ? contact_guard!(parts,rows,frame,command;require_all=complete_contacts) : nothing
    companions && motion_companion!(parts,rows,frame)
    domain=nothing
    if domains && command[1]==6 && isempty(ids) && isnothing(phase) &&
        !isempty(parts) && all(p->p.kind=="clock",parts)
        domain=click_domain(rows,frame,command,parts;excluded=domain_excluded)
        scope=domain_sources(domain)
    end
    sites=Set{Pixel}()
    overlap=false
    for p in parts,w in p.writes
        point=w[1:2]
        overlap |= point in sites
        push!(sites,point)
    end
    # A held part writes nothing, but its required stationary pixels can
    # still conflict with a moving parent. Do not score an unresolved union.
    contested=any(p->any(m->m.independent,get(p,:members,())),parts)
    status=command[1]==7 ? "isolated" : isempty(ids) && isempty(scope) ? "unseen" : isempty(parts) ? "unbound" :
        overlap ? "overlap" : contested || any(p->p.mode=="unknown",parts) ? "partial" : "forecast"
    contract=(;version=operator_version,before,command,sources=[a.event_id for a in examples],
        status,parts,scope,phase,contact)
    return isnothing(domain) ? contract : (;contract...,domain)
end

function settle_response_operator(contract,prior,entry,pattern;operator_version=RESPONSE_OPERATOR_VERSION)
    contract.version==operator_version && operator_version in (49,RESPONSE_OPERATOR_VERSION) && contract.before==pattern.before==prior.event["event_id"] &&
        contract.command==action_key(entry.event["action"]) &&
        pattern.event==entry.event["event_id"] || error("Unbound response operator")
    before=last(prior.observation.frames)
    after=last(entry.observation.frames)
    continuous=pattern.boundary==:continuous && all(w->w.alignment==:aligned,pattern.windows)
    actual=continuous ? response_edits(before,after) : nothing
    ready=contract.status=="forecast"
    # A partial or conflicting proposal cannot contribute a joint prediction.
    correct=predicted=0
    part_results=map(contract.parts) do p
        function result(status,correct)
            hasproperty(p,:members) || return (;status,correct)
            return (;status,correct,members=rigid_member_results(p,after,continuous,status))
        end
        if !continuous || p.mode=="unknown"
            return result(continuous ? "undecided" : "boundary",nothing)
        end
        good=count(p.writes) do w
            x,y,old,new=w
            before[y+1,x+1]==old && old!=new || error("Wrong preimage in response operator")
            after[y+1,x+1]==new
        end
        agrees=good==length(p.writes)
        if p.kind=="clock" || p.kind=="strip"
            x,y,w,h,c=p.box
            n=p.size
            rect=(x+(p.edge==1 ? n : 0),y+(p.edge==3 ? n : 0),
                w-(p.edge<=2 ? n : 0),h-(p.edge>2 ? n : 0))
            agrees &= 0 in rect[3:4] || response_rect_value(after,rect...)==c
        elseif p.kind=="rigid"
            agrees &= rigid_retained(after,p)
        elseif p.kind=="placement"
            agrees &= response_rect_value(after,p.destination[1:4]...)==p.destination[5]
        elseif p.kind=="translation"
            # The overlap may have no writes, but must remain occupied.
            x,y,w,h,c=p.box
            dx,dy=p.mode=="hold" ? (0,0) : p.shift
            agrees &= response_rect_value(after,x+dx,y+dy,w,h)==c
        elseif p.kind=="same_image"
            agrees=isempty(actual)
        elseif p.kind=="permutation"
            agrees=all(response_rect_value(after,point...,p.shape...)==c for (point,c) in zip(p.ring,p.colors))
        elseif p.kind=="cycle"
            colors=first(a.result.result for a in p.attempts if a.status=="fitted")
            agrees=all(response_rect_value(after,point...,p.shape...)==c for (point,c) in zip(p.ring,colors))
        end
        if ready
            predicted+=length(p.writes)
            correct+=good
        end
        return result(agrees ? "supported" : "refuted",good)
    end
    score=if continuous && ready
        (;predicted,correct,extra=predicted-correct,missed=length(actual)-correct)
    end
    status=!continuous ? "boundary" : !ready ? "abstained" :
        predicted==correct==length(actual) && all(r->r.status=="supported",part_results) ? "supported" : "refuted"
    phase=if !isnothing(contract.phase)
        !continuous ? "boundary" : response_phases(pattern)==contract.phase.phases ? "supported" : "refuted"
    end
    return (;event=pattern.event,status,changed=continuous ? length(actual) : nothing,score,parts=part_results,phase)
end

# This timing includes generation, proof search and both pure paths. The
# allocation counter is process-wide. Neither enters the dispatch digest.
function measured_response_operator(trials,before,frame,action,index;previous_repaint=nothing,domain_excluded=(),timing=nothing,initial_reader=nothing)
    work=@timed freeze_response_operator(trials,before,frame,action;index,previous_repaint,domain_excluded,timing,initial_reader)
    count_work!("operator_freeze_ns",round(Int,work.time*1e9))
    count_work!("operator_freeze_allocated_bytes",work.bytes)
    count_work!("operator_parts",length(work.value.parts))
    return work.value
end

# Group all trials for settlement. Only pre-existing permissions may
# contribute to a committed relation or a controlling offer.
phase_bids(p,admitted_only)=!admitted_only || !isnothing(p.admission)
function phase_relations(input,parts,admitted_only)
    grouped=Dict{Int,Vector{Tuple{Int,Int,Int,String}}}()
    for p in parts
        contributions=get!(Vector{Tuple{Int,Int,Int,String}},grouped,something(p.phase.index,-1))
        phase_bids(p,admitted_only) || continue
        release=get(p,:release,nothing)
        !isnothing(release) && release.fit.status=="blocked" && continue
        for (x,y,proof) in p.cells
            push!(contributions,(x,y,p.value,string(p.definition,"/",proof)))
        end
        isnothing(release) || contribute_release!(contributions,p,release)
    end
    return [phase_write_relation(input,effect_phase(i==-1 ? nothing : i),grouped[i])
        for i in sort!(collect(keys(grouped)))]
end

# A speculative consumer of an effect relation never sends actions. The
# dispatcher issues one command even when several definitions agree.
function freeze_invented_response(input,records;verify=false,d=derive_effect_decompositions(),history=nothing,admitted_only=false)
    parts=NamedTuple[]
    ordered=sort!(collect(records);by=r->r.image.definition)
    counts=Dict{Tuple,Int}()
    for r in ordered
        p=r.image.program
        haskey(p,:transport_version) && continue
        key=effect_columns_key(p)
        counts[key]=get(counts,key,0)+1
    end
    folds=Dict{Tuple,NamedTuple}()
    direct=Dict{Tuple,NamedTuple}()
    catalog=isempty(ordered) ? nothing : effect_catalog(d)
    for row in ordered
        (;image,admission)=row
        p=image.program
        check_effect_image(image,d,catalog)
        reusable=!haskey(p,:transport_version) && counts[effect_columns_key(p)]>1
        out=run_checked_effect(input,image,d;shared=reusable ? folds : nothing)
        if verify
            reference=run_checked_effect(input,image,d;direct=true,shared=reusable ? direct : nothing)
            same_relation(reference.table,out.table) &&
                output_verdict(out.table,EffectRelationTarget(keys(reference.table.rows)))==:supported ||
                error("Generated relation changed during lowering")
        end
        p=image.program
        cells=Tuple{Int,Int,Int}[]
        for ((x,y,value),proof) in sort!(collect(out.table.rows);by=first)
            push!(cells,(x,y,parse(Int,proof)))
            value==p.value || error("Unbound generated value")
        end
        release=if !isnothing(history) && !isempty(cells) && release_program(p)
            read_release(input,image,cells,history)
        end
        occurrence=(;image.definition,admission=isnothing(admission) ? nothing : admission.id,
            p.phase,p.old,p.value,cells,out.filtered,out.projected,out.updates)
        isnothing(release) || (occurrence=(;occurrence...,release))
        push!(parts,haskey(out,:boundary) ? (;occurrence...,out.boundary) : occurrence)
    end
    relations=phase_relations(input,parts,admitted_only)
    return freeze_effect_contract(input,relations;trace=(;parts))
end

function phase_offer_state(bank,command,selected,response,commands,experiment,admitted_only,repair_probes)
    parts=response.trace.parts
    definitions=String[p.definition for p in parts if !isnothing(p.admission) && !isempty(p.cells)]
    eligible=experiment && command in commands && all(r->isempty(r.conflicts),response.relations) &&
        !any(p->phase_bids(p,admitted_only) && release_open(p),parts)
    repairs=repair_probes && eligible && isempty(definitions) ? phase_repair_witnesses(bank,selected,parts) : nothing
    trial=!isnothing(repairs) && !isempty(repairs)
    trial && append!(definitions,unique([w.definition for w in repairs]))
    proposed=eligible && !isempty(definitions)
    call=(;command,response,proposed)
    (;call=trial ? (;call...,repairs) : call,definitions,trial,repairs,proposed)
end

function effect_menu(knowledge,prior,ranked;frozen=false,verify=false,experiment=true,release=false,admitted_only=false,repair_probes=false)
    repair_probes && !admitted_only && error("A repair trial cannot publish a phase write")
    bank=knowledge.constructions
    index=knowledge.dependencies
    offers=NamedTuple[]
    calls=NamedTuple[]
    commands=sort!(unique([action_key(r.action) for r in ranked if r.action["id"] in 1:6]))
    legal=sort!(unique(Int[i for i in prior.observation.available_actions if i in 1:6]))
    excluded=NamedTuple[]
    if !frozen && !isempty(bank.effect_images)
        actions=Dict(action_key(r.action)=>r.action for r in ranked if r.action["id"] in 1:6)
        for i in legal
            i==6 || get!(actions,(i,-1,-1),Dict("id"=>i))
        end
        relevant=Dict{PublicActionKey,Vector{NamedTuple}}()
        for record in sort!(collect(values(bank.effect_images));by=r->r.image.definition)
            b=record.image.binding
            # A full click with a previously learned method is comparable
            # only on a currently bound legal menu. Never invent a grid map.
            reason=if b.command[1] ∉ legal
                "unavailable"
            elseif !haskey(actions,b.command)
                "unbound_menu_position"
            elseif b.extent!=size(last(prior.observation.frames))
                "extent"
            elseif !effect_method_current(index,record)
                "withdrawn"
            end
            if isnothing(reason)
                push!(get!(Vector{NamedTuple},relevant,b.command),record)
            else
                push!(excluded,(;record.image.definition,reason))
            end
        end
        d=derive_effect_decompositions()
        for command in sort!(collect(keys(relevant)))
            action=actions[command]
            input=freeze_effect_input(prior,action)
            history=release ? (;knowledge.trials,index.invalid) : nothing
            response=freeze_invented_response(input,relevant[command];verify,d,history,admitted_only)
            state=phase_offer_state(bank,command,relevant[command],response,commands,experiment,admitted_only,repair_probes)
            (;proposed,definitions,trial,repairs)=state
            push!(calls,state.call)
            proposed || continue
            reads=String[]
            for r in relevant[command]
                r.image.definition in definitions || continue
                union!(reads,r.image.path.sources)
                trial || union!(reads,[r.admission.before,r.admission.event])
            end
            for part in response.trace.parts
                phase_bids(part,admitted_only) && haskey(part,:release) && union!(reads,part.release.sources)
            end
            probe=(;before=input.scope.before,command,response.seal,definitions,reads=sort!(reads))
            trial && (probe=(;probe...,repairs))
            push!(offers,(;action,probe))
        end
    end
    menu=(;legal,commands,calls,excluded,experiment)
    return (;offers,menu=repair_probes ? (;menu...,repair_version=1) : menu)
end

function bind_effect_menu(menu,action;primary=false,served=false)
    command=action_key(action)
    ix=findfirst(c->c.command==command,menu.calls)
    call=isnothing(ix) ? nothing : menu.calls[ix]
    (!primary || served) && (!served || !isnothing(call) && call.proposed) ||
        error("Unproposed generated relation cannot own a command")
    participation=primary ? "primary_experiment" : served ? "shared_experiment" :
        isnothing(call) ? "no_method" : "same_command"
    return (;menu,command,participation)
end

function settle_invented_response!(knowledge,decision,prior,entry,pattern,groups;
        frozen=false,endpoint_view=nothing,read_generation=nothing)
    frozen && !isnothing(read_generation) && error("Frozen generation journal")
    command=action_key(entry.event["action"])
    decision.command==command || error("Changed invented response action")
    call=findfirst(c->c.command==command,decision.menu.calls)
    parts=NamedTuple[]
    judgment=nothing
    seal=nothing
    if !isnothing(call)
        contract=decision.menu.calls[call].response
        judgment=judge_effect_relation(contract,prior,entry,pattern;endpoint_view)
        seal=contract.seal
        frame=last(prior.observation.frames)
        for p in contract.trace.parts
            phase=p.phase.index
            i=isnothing(phase) ? length(pattern.windows) : phase+1
            wrong=Pixel[]
            status=if pattern.boundary!=:continuous || i<=length(pattern.windows) &&
                    any(j->pattern.windows[j].alignment!=:aligned,1:i)
                "unreadable"
            elseif i>length(pattern.windows)
                "refuted"
            elseif isempty(p.cells)
                "no_targets"
            else
                actual=entry.observation.frames[i]
                for (x,y,_) in p.cells
                    frame[y+1,x+1]==p.old || error("Incorrect generated preimage")
                    actual[y+1,x+1]==p.value || push!(wrong,(x,y))
                end
                !isempty(wrong) ? "refuted" : release_open(p) ? "unresolved" : "supported"
            end
            push!(parts,(;p.definition,status,wrong))
        end
    end
    audience=isnothing(call) ? () : contract.trace.parts
    generation=frozen ? nothing : advance_output_constructions!(knowledge,Val(:phase_writes),entry,pattern,parts,groups;
        read_generation,parts=audience,repair_probes=get(decision.menu,:repair_version,0)===1)
    return (;seal,judgment,parts,generation)
end

function check_effect_permissions(index,record,action,before;context=nothing)
    haskey(record,"effect_invention") || return
    decision=record["effect_invention"]
    decision.command==action_key(action) || error("Unbound invented effect")
    branches=get(record,"phase_branch_version",0)
    get(decision.menu,:repair_version,0)===(branches===2 ? 1 : 0) ||
        error("Changed phase repair protocol")
    release=get(record,"effect_transport_version",0)===6
    if release && !isempty(decision.menu.calls)
        isnothing(context) && error("Missing release archive")
        context.knowledge.dependencies===index || error("Unbound release dependency graph")
        check_release_calls(context.knowledge,context.entry,decision.menu;
            admitted_only=branches in (1,2))
    end
    for call in decision.menu.calls
        contract=call.response
        contract.scope.before==before && contract.scope.command==call.command &&
            contract.seal==semantic_hash(Base.structdiff(contract,(;seal=nothing))) ||
            error("Invalid generated relation seal")
        for p in contract.trace.parts
            if haskey(p,:release)
                release && isdisjoint(p.release.sources,index.invalid) || error("Withdrawn release history")
            end
            for ref in (p.definition,p.admission)
                isnothing(ref) && continue
                ref ∉ index.invalid && haskey(index.owners,ref) || error("Withdrawn effect relation")
            end
            if !isnothing(p.admission)
                a=index.owners[p.admission].origin
                a.kind==:effect_admission && a.definition==p.definition ||
                    error("Unrelated effect admission")
            end
        end
    end
end
