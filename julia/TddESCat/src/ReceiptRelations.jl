function read_open_repair(knowledge,contract,fragments,event,effects,after,groups,boundary)
    probe=contract.repair_probe
    owner=knowledge.open_repairs[probe.request.id]
    owner.request==probe.request && probe.before==contract.before_ref==event["before_ref"] &&
        probe.action==contract.action==event["action"] || error("Open repair observation lost its original owner")
    rule=owner.duty.rule
    freeze_open_repair_ports(rule,fragments)==probe.ports || error("Open repair ports changed after dispatch")
    measured=measure_joint((;model=rule,fragments),after;effects,groups,boundary)
    outputs=[(;p.port,p.channel,actual=get(measured.actual,p.channel,nothing),status=measured.assessments[p.channel]) for p in probe.ports]
    truth=joint_query_truth(measured.assessments)
    return (;question=contract.question,request=probe.request.id,origin=probe.request.event,
        event=event["event_id"],before=probe.before,scope=probe.scope,prior=probe.prior,truth,outputs)
end

function read_output_observation(probe,before,after,groups)
    if probe.family==:count
        scope=probe.numeric_scope
        pre=frozen_count_members(scope,before,public_components(before))
        post=frozen_count_members(scope,after,groups)
        (isnothing(pre) || length(pre)!=scope.before || isnothing(post)) && return nothing
        return (;value=length(post),points=quantity_source_points(scope,pre,post,before))
    elseif probe.family==:measurement
        scope=probe.numeric_scope
        frozen_numeric_value(scope,before,nothing)==scope.before || return nothing
        value=frozen_numeric_value(scope,after,nothing)
        isnothing(value) && return nothing
        x,y,width,height=meter_window(scope.source.binding.face.box)
        return (;value,points=Set((u,v) for u in x:x+width-1 for v in y:y+height-1))
    end
    value=read_scoped_joint_visual((;probe.family,basis=probe.operand),groups)
    isnothing(value) && return nothing
    points=effect_points(probe.operand)
    if probe.family==:translation
        dx,dy=value
        for (x,y,_) in probe.operand
            u,v=x+dx,y+dy
            before[v+1,u+1]!=after[v+1,u+1] && push!(points,(u,v))
        end
    end
    return (;value,points)
end

function output_observation_sample(frozen,reading,prior,result,pattern,link)
    probe=frozen.probe
    event=result.event
    value=reading.value
    expected=value isa Tuple ? value : (value,)
    observed_windows=construction_windows((;effect=nothing,pattern,prior,result);reading.points)
    source=(;event=event["event_id"],before=event["before_ref"],domain=trial_domain(prior.observation),
        role=semantic_hash(probe.operand),probe.operand,
        rows=frozen.inputs.bindings,frozen.interface_rows,expected,readable=true,pattern,phase=:final,
        command=event["action"],observed_windows,residual_sources=(),frozen.inputs.previous_action,
        cutoff=event["sequence"],output_observation=link)
    return hasproperty(probe,:numeric_scope) ? merge(source,(;probe.numeric_scope)) : source
end

function record_joint_output_observation!(knowledge,frozen,answer,readings,sources,prior,result,pattern,directory)
    probe=frozen.probe
    samples=map(zip(frozen.observations,readings)) do (port,reading)
        link=(;answer.question,answer.scope,port=port.probe.port)
        output_observation_sample(port,reading,prior,result,pattern,link)
    end
    push!(sources,(;answer.event,answer.before,answer.question,answer.scope,row=answer.value,
        values=answer.ports,expected=getproperty.(probe.ports,:expected),samples))
    if length(sources)==2
        rule=only(r for r in knowledge.rules if r.id==probe.rule)
        return extend_joint_output_construction!(knowledge,rule,probe,sources,directory)
    end
    return nothing
end

function output_observation_witness(source)
    value=hasproperty(source,:row) ? source.row : length(source.expected)==1 ? only(source.expected) : source.expected
    return (;source.event,source.before,value)
end

function observed_construction_sources(bank,task,sources)
    owner=bank.tasks[task]
    events=getproperty.(sources,:event)
    owner.extended_sources[end-length(events)+1:end]==events || error("Output construction lost the observed receipts")
    for source in sources
        trained=only(s for s in owner.front.sources if s.event==source.event)
        output_observation_witness(trained)==output_observation_witness(source) &&
            trained.operand==source.operand && trained.rows==source.rows &&
            trained.output_observation==source.output_observation || error("Output construction changed its measured inputs")
    end
    return owner.extended_sources
end

function output_observation_gain(bank,scope,event,task)
    records=bank.output_observations[scope]
    index=findfirst(r->r.event==event,records)
    isnothing(index) && error("Output observation is absent from its confirmed scope")
    sources=records[1:index]
    current=last(sources)
    joint=hasproperty(current,:row)
    question=joint ? current.question : current.output_observation.question
    observations=output_observation_witness.(sources)
    events=getproperty.(observations,:event)
    consumer=if index==1
        isnothing(task) || error("A first output observation cannot close the construction input")
        next_question=service_question_key(:effect_discrimination,output_observation_identity(scope,events))
        (;kind="output_observation",question=next_question)
    elseif joint
        owner=bank.joint_problems[task]
        owner.refinement.scope==scope && owner.refinement.events==events ||
            error("Joint construction lost its complete observed receipts")
        for s in sources
            row=owner.observations[s.event]
            output_observation_witness(row)==output_observation_witness(s) && row.question==s.question ||
                error("Joint construction changed a complete observed receipt")
        end
        parents=NamedTuple[]
        for (port,p) in enumerate(owner.refinement.parents)
            isnothing(p.task) && continue
            observed_construction_sources(bank,p.task,[s.samples[port] for s in sources])
            push!(parents,(;port,task=p.task))
        end
        isempty(parents) && error("Joint observation did not reach a parent construction")
        (;kind="joint_output_construction",task,sources=owner.order,parents)
    else
        training=observed_construction_sources(bank,task,sources)
        (;kind="typed_output_construction",task,sources=training)
    end
    return (;event,question,scope,observations,consumer)
end

function verified_output_observation_gains(bank,gains;changes=nothing)
    allunique(g.scope for g in gains) || error("Repeated output observation gain")
    verified=map(gains) do claim
        measured=output_observation_gain(bank,claim.scope,claim.event,get(claim.consumer,:task,nothing))
        measured==claim || error("Output observation gain differs from its current consumer")
        observations=measured.observations
        record_learning_change!(changes,measured.event,measured.consumer.kind,measured.question,measured.scope,
            observations[1:end-1],observations,measured)
        measured
    end
    return verified
end

function settle_output_observations!(knowledge,item,contracts,prior,result,effects,groups,boundary,directory;
                                     learn=true,gains=nothing)
    answers=Dict{String,NamedTuple}()
    for c in contracts
        hasproperty(c,:output_observation) || continue
        probe=c.output_observation
        event=result.event
        probe.before==c.before_ref==event["before_ref"]==prior.event["event_id"] &&
            probe.action==c.action==event["action"] && event["completion"]=="confirmed" ||
            error("Output observation moved to a different action")
        frozen=only(o for o in item.output_observations if o.probe==probe)
        pattern=effects.pattern
        window=query_window(boundary,:final,-1;global_extent=true)
        complete=window.readable && !isnothing(pattern) && all(w->w.alignment==:aligned,pattern.windows)
        joint=hasproperty(probe,:ports)
        before,after=last(prior.observation.frames),last(result.observation.frames)
        ports=joint ? probe.ports : [probe]
        readings=[complete ? read_output_observation(p,before,after,groups) : nothing for p in ports]
        values=[isnothing(r) ? nothing : r.value for r in readings]
        value=any(isnothing,values) ? nothing : joint ? Tuple(Iterators.flatten(v isa Tuple ? v : (v,) for v in values)) : only(values)
        answer=(;c.question,probe.scope,event=event["event_id"],before=probe.before,value)
        joint && (answer=merge(answer,(ports=values,)))
        answers[c.question]=answer
        learn && !isnothing(value) || continue
        sources=get!(Vector{NamedTuple},knowledge.constructions.output_observations,probe.scope)
        any(s->s.event==answer.event,sources) && continue
        probe.previous==getproperty.(sources,:event) && length(sources)<2 ||
            error("Output observation changed the original evidence cutoff")
        task=if joint
            record_joint_output_observation!(knowledge,frozen,answer,readings,sources,prior,result,pattern,directory)
        else
            push!(sources,output_observation_sample(frozen,only(readings),prior,result,pattern,(;c.question,probe.scope)))
            if length(sources)==2
                rule=only(r for r in knowledge.rules if r.id==probe.rule)
                extend_output_construction!(knowledge,probe,only(rule.effects).output_relation,sources,current_learning_library(directory))
            end
        end
        isnothing(gains) || push!(gains,output_observation_gain(knowledge.constructions,probe.scope,answer.event,task))
    end
    return answers
end

function publish_receipt_regions!(knowledge,store,entry,view=receipt_regions(entry);previous=nothing)
    event = entry.event
    view.event == event["event_id"] || error("Grounding belongs to a different public receipt")
    frames = [(frame=index-1,shared_frame=shared_public_frame!(store,entry.observation.frames[index]),
        shape=size(regions.owner),regions=length(regions.groups),
        shared_boundaries=length(regions.boundaries),boundary_sha256=region_boundary_digest(regions),
        members_sha256=region_membership_digest(regions),changed_pixels=view.differences[index],
        topology=view.topology[index])
        for (index,regions) in enumerate(view.frames)]
    source_semantics = isnothing(view.pattern) ? nothing : consume_receipt_pattern(view.pattern,previous,entry)
    atomic_json(store_path(store,"grounding",view.event * ".json"),
        (;schema_version=1,event=view.event,before=event["before_ref"],frames,
            transient_colors=isnothing(view.transients) ? nothing : sort!(collect(view.transients)),
            response_blob=event["response_blob"],source_semantics))
    knowledge.receipt = view
    return view
end

public_component_order(shape) = (length(shape),anchor(shape))
public_components(frame) = sort!(color_components(frame).groups;by=public_component_order)

function screen_color(frame, (x,y))
    return checkbounds(Bool,frame,y+1,x+1) ? Int(frame[y+1,x+1]) : nothing
end

function support_relation_truth(before, outputs, operation)
    unread = false
    for (point,observed) in outputs
        expected=support_output_color(before,operation,point)
        if isnothing(expected) || isnothing(observed)
            unread=true
        elseif expected!=observed
            return disproven
        end
    end
    return unread ? unknown_truth : proven
end

"""Compare a compact observed relation with the entire read domain.

Each edit stores x, y, old, new in column-major coordinate order. The read
rectangle outside the edits is an identity relation over the before frame.
"""
function verify_receipt_window(window::ReceiptWindow,before,after)
    window.before_size == (isnothing(before) ? nothing : size(before)) &&
        window.after_size == size(after) || error("Receipt window changed its read extent")
    edits = window.edits
    if window.alignment != :aligned
        isempty(edits) || error("Unaligned receipt has a cross-phase edit")
        return nothing
    end
    size(before) == size(after) && length(edits) % 4 == 0 || error("Malformed screen transition")
    i = 1
    for x in axes(after,2), y in axes(after,1)
        old,new = before[y,x],after[y,x]
        old == new && continue
        i+3 <= length(edits) && (x-1,y-1,old,new) == (edits[i],edits[i+1],edits[i+2],edits[i+3]) ||
            error("Receipt pattern does not reconstruct an observed edit")
        i += 4
    end
    i == length(edits)+1 || error("Receipt pattern contains an unobserved edit")
    return (changed=length(edits) ÷ 4,held=length(after)-length(edits) ÷ 4)
end

"""Read a finite set of screen addresses in one original receipt window.

A transition uses either the previous frame or the pre-action frame. When
continuity breaks the after colors are still observations, while the requested
transition has an open domain. The finite-domain witness is local to the
requested addresses and phase.
"""
function receipt_relation_material(pattern::ReceiptPattern,index,prior,entry,points;from_before=false,signature=nothing)
    frames = entry.observation.frames
    entry.event["event_id"]==pattern.event && entry.event["before_ref"]==pattern.before &&
        (isnothing(prior) || prior.event["event_id"]==pattern.before) &&
        length(frames)==length(pattern.windows) || error("Receipt query requires its original sources")
    checkbounds(frames,index+1)
    right = frames[index+1]
    # In-memory adjacent observations may only carry their predecessor link.
    # The ordinal gates reads inside this evaluation and is never published as a receipt sequence.
    numbered=haskey(entry.event,"sequence")
    isnothing(prior) || haskey(prior.event,"sequence")==numbered ||
        error("Receipt pair mixes numbered and unnumbered sources")
    position=numbered ? entry.event["sequence"] : 1
    sequence=Dict(pattern.event=>position)
    read_prior = from_before || index==0
    left = if read_prior
        isnothing(prior) ? nothing : last(prior.observation.frames)
    else
        frames[index]
    end
    first_window = from_before ? 1 : index+1
    prior_obs=isnothing(prior) ? nothing : prior.observation
    boundary=receipt_source_boundary(prior_obs,entry.observation)
    pattern.boundary==boundary && pattern.before_phase==(isnothing(prior_obs) ? nothing : length(prior_obs.frames)-1) ||
        error("Receipt query changed its original boundary")
    reason=:aligned
    for i in first_window:index+1
        previous_size=i>1 ? size(frames[i-1]) : isnothing(prior_obs) ? nothing : size(last(prior_obs.frames))
        w=pattern.windows[i]
        alignment=i==1 && boundary!=:continuous ? boundary : previous_size==size(frames[i]) ? :aligned : :changed_global_extent
        (w.before_size,w.after_size,w.alignment)==(previous_size,size(frames[i]),alignment) ||
            error("Receipt query changed its window domain")
        reason==:aligned && (reason=alignment)
    end
    aligned = reason==:aligned
    aligned && (isnothing(left) || size(left)!=size(right)) && error("Aligned screen read lost its input")
    reads = copy(sequence)
    if aligned && read_prior
        predecessor=numbered ? prior.event["sequence"] : 0
        predecessor<position || error("Pre-action relation source is out of order")
        reads[pattern.before]=predecessor
    end
    addresses = sort!(unique!(collect(Pixel,points)))
    isempty(addresses) && throw(ArgumentError("Receipt query needs a declared pixel domain"))
    for (x,y) in addresses
        checkbounds(right,y+1,x+1)
    end
    # Stable legacy names for ordinary single-address reads. A larger requested
    # range and a net read have distinct identities even on identical frames.
    suffix = length(addresses)==1 ? join(only(addresses),"-") : semantic_hash(addresses)
    scope_key = from_before ? "pre-action-to-$index" : string(index)
    isnothing(signature) || (scope_key *= "-"*suffix)
    scope(phase) = RelationScope(entry.observation.guid,pattern.event,scope_key,"receipt-source",phase)
    columns = [("Integer","timeless"),("Integer","timeless"),("Color","before"),("Color","after")]
    name = isnothing(signature) ? "screen_transition-"*suffix : "screen_transition"
    transition = RelationEvaluation(scope("transition"),reads,position+1)
    rows = aligned ? [(x,y,Int(left[y+1,x+1]),Int(right[y+1,x+1])) for (x,y) in addresses] : Tuple[]
    observe_relation!(transition,name,columns,rows;event_reads=keys(reads),domain_complete=aligned,enumerated=aligned)
    table = read_relation_range!(transition,name,(nothing,nothing,nothing,nothing))
    expression = isnothing(signature) ? nothing : relation_atom!(signature,name,columns;phase="transition")
    binding=(;evaluation=transition,expression,transition=table)
    if aligned
        return (;binding...,observed=table,read=only(values(transition.reads)),sources=sort!(collect(keys(reads))),reason)
    end
    after = RelationEvaluation(scope("after"),sequence,position+1)
    name = "screen_read-"*suffix
    observe_relation!(after,name,columns[[1,2,4]],[(x,y,Int(right[y+1,x+1])) for (x,y) in addresses];
        event_reads=keys(sequence),domain_complete=true)
    observed = read_relation_range!(after,name,(nothing,nothing,nothing))
    return (;binding...,observed,read=only(values(after.reads)),sources=[pattern.event],reason)
end

function receipt_pixel_query(pattern::ReceiptPattern,index,prior,entry,x,y)
    material=receipt_relation_material(pattern,index,prior,entry,[(x,y)])
    return (;row=only(keys(material.observed.rows)),material.read,material.sources)
end

function consume_receipt_pattern(pattern::ReceiptPattern,prior,entry)
    before = isnothing(prior) ? nothing : last(prior.observation.frames)
    boundary = receipt_source_boundary(isnothing(prior) ? nothing : prior.observation,entry.observation)
    before_phase = isnothing(prior) ? nothing : length(prior.observation.frames)-1
    length(pattern.windows)==length(entry.observation.frames) &&
        pattern.boundary==boundary && pattern.before_phase==before_phase &&
        pattern.public_after==receipt_public_reads(entry.observation) &&
        isequal(pattern.public_before,isnothing(prior) ? nothing : receipt_public_reads(prior.observation)) ||
        error("Receipt pattern is missing real observations")
    windows = map(enumerate(entry.observation.frames)) do (i,after)
        window = pattern.windows[i]
        alignment = i==1 && boundary!=:continuous ? boundary :
            size(before)==size(after) ? :aligned : :changed_global_extent
        window.alignment==alignment || error("Receipt pattern changed the public alignment boundary")
        coverage = verify_receipt_window(window,before,after)
        x,y = isempty(window.edits) ? (0,0) : (Int(window.edits[1]),Int(window.edits[2]))
        query = receipt_pixel_query(pattern,i-1,prior,entry,x,y)
        last(query.row) == after[y+1,x+1] || error("Source relation does not return the observed pixel")
        before = after
        (;phase=i-1,before_size=window.before_size,after_size=window.after_size,
            window.alignment,edits=bytes2hex(window.edits),coverage,query)
    end
    return (;schema_version=1,pattern.event,pattern.before,pattern.before_phase,pattern.boundary,
        pattern.public_before,pattern.public_after,windows)
end

const BEFORE_ROLE_COLUMN = ("RoleBefore","before")
const BEFORE_COLOR_COLUMN = ("Color","timeless")

open_role_geometry(shape) = semantic_hash(sort!(position_offsets(shape)))
open_effect_reader(family,bound,other) = family==:pigment ? Int(first(other)[3]) : anchor(other).-anchor(bound)

function nearest_open_role(basis,groups)
    isempty(groups) && return nothing
    distance(shape)=sum(abs,anchor(shape).-basis)
    nearest=minimum(distance,groups)
    hits=filter(shape->distance(shape)==nearest,groups)
    return length(hits)==1 ? only(hits) : nothing
end

function open_effect_rows(family,bound,groups)
    named = Dict{String,Vector{MotionShape}}()
    for shape in groups
        shape==bound && continue
        selector=open_role_geometry(shape)
        push!(get!(Vector{MotionShape},named,selector),shape)
    end
    values = Dict{String,Any}()
    basis=anchor(bound)
    for (geometry,alternatives) in named
        if length(alternatives)==1
            values[geometry]=open_effect_reader(family,bound,only(alternatives))
        end
        nearest=nearest_open_role(basis,alternatives)
        isnothing(nearest) || (values["nearest/"*geometry]=open_effect_reader(family,bound,nearest))
        directions=Dict{Tuple{Int,Int},Vector{MotionShape}}()
        for shape in alternatives
            direction=sign.(anchor(shape).-basis)
            push!(get!(Vector{MotionShape},directions,direction),shape)
        end
        for ((dx,dy),local_roles) in directions
            nearest=nearest_open_role(basis,local_roles)
            isnothing(nearest) || (values["nearest/"*string(dx)*"/"*string(dy)*"/"*geometry]=
                open_effect_reader(family,bound,nearest))
        end
    end
    return values
end

function interface_component_count(role,groups)
    names=[semantic_hash(shape_template(g)) for g in groups]
    counts=program_template_counts(names)
    return (anchor(role)...,get(counts,semantic_hash(shape_template(role)),0))
end

function selected_before_role(selector,bound,groups,index=nothing;layout=nothing)
    if startswith(selector,"partition-role/")
        isnothing(layout) && return nothing
        selector=="partition-role/"*semantic_hash([layout.template,layout.members]) || error("Partition identity differs")
        parents=[g for g in groups if length(g)==length(layout.template) && shape_template(g)==layout.template]
        length(parents)==1 || return nothing
        parent=only(parents)
        x0,y0=anchor(parent)
        members=Set(layout.members)
        cells=filter(c->(c[1]-x0,c[2]-y0) in members,parent)
        return isempty(cells) || length(cells)!=length(members) ? nothing : cells
    end
    basis=anchor(bound)
    fields=split(selector,'/')
    candidates=filter(!=(bound),matching_supports(index,groups,:geometry_sha256,last(fields)))
    if length(fields)==4
        direction=(parse(Int,fields[2]),parse(Int,fields[3]))
        filter!(shape->sign.(anchor(shape).-basis)==direction,candidates)
    end
    other=length(fields)==1 ? (length(candidates)==1 ? only(candidates) : nothing) :
        nearest_open_role(basis,candidates)
    return other
end

"""Read only the requested addresses in an ordered interval of a confirmed receipt.

Phase -1 is the last public frame before dispatch. A net hold and a hold
throughout the path are different claims. Invisible addresses never imply a
specific background colour, even if both ends are outside the current view.
"""
function read_effect_support(pattern::ReceiptPattern,prior,entry,points;
        from_phase=-1,to_phase=length(pattern.windows)-1,obscured=(),role=nothing)
    event=entry.event
    event["completion"]=="confirmed" && event["event_id"]==pattern.event &&
        event["before_ref"]==pattern.before && prior.event["event_id"]==pattern.before ||
        error("Effect support changed its confirmed sources")
    prev,next=prior.observation,entry.observation
    frames=next.frames
    pattern.boundary==receipt_source_boundary(prev,next) && pattern.before_phase==length(prev.frames)-1 &&
        length(frames)==length(pattern.windows) || error("Effect support changed its phase domain")
    from_phase isa Int && to_phase isa Int && -1<=from_phase<to_phase<length(frames) ||
        throw(ArgumentError("Expected a forward interval inside one public receipt"))
    material=sort!(unique!(Pixel[pt for pt in points]))
    hidden=Set{Tuple{Int,Pixel}}(obscured)
    frame(i)=i<0 ? last(prev.frames) : frames[i+1]
    changed=NTuple{4,Int}[]
    held=NTuple{3,Int}[]
    unknown=NamedTuple[]
    writes=NTuple{5,Int}[]
    returned=Pixel[]
    for point in material
        x,y=point
        old=screen_color(frame(from_phase),point)
        first_color=old
        missing=(from_phase,point) in hidden ? :obscured : nothing
        first_gap=from_phase
        start=length(writes)
        for i in from_phase+1:to_phase
            new=screen_color(frame(i),point)
            alignment=pattern.windows[i+1].alignment
            reason=if (i,point) in hidden || (i-1,point) in hidden
                :obscured
            elseif isnothing(old)
                isnothing(new) ? :outside_view : :appeared
            elseif isnothing(new)
                :disappeared
            elseif alignment!=:aligned
                alignment
            end
            if !isnothing(reason)
                isnothing(missing) && ((missing,first_gap)=(reason,i))
            elseif old!=new
                push!(writes,(i,x,y,old,new))
            end
            old=new
        end
        if !isnothing(missing)
            push!(unknown,(;point,phase=first_gap,reason=missing))
        elseif first_color!=old
            push!(changed,(x,y,first_color,old))
        else
            push!(held,(x,y,old))
            length(writes)>start && push!(returned,point)
        end
    end
    length(changed)+length(held)+length(unknown)==length(material) || error("Lost an addressed effect")
    source=(;pattern.event,pattern.before,from_phase,to_phase,role,addresses=length(material))
    return (;source,changed,held,unknown,returned,writes=sort!(writes))
end
