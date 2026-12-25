# A public foreground can contain several copies of the same local schema.
# Group instances by a repeated internal reading. A second support may be
# determined by the member set, even when no individual offset is constant.
struct FamilyReading
    site::Address
    form::Vector{Address}
    ink::UInt8
    key::UInt8
end

struct FamilyShape
    points::Vector{Address}
    hubs::Vector{Address}
    hub_value::UInt8
    active::UInt8
    idle::UInt8
    wire::UInt8
    inclusive::Bool
end

struct FamilyPose
    locations::Vector{Address}
    keys::Vector{UInt8}
    selected::Int
end

struct FamilyTransition
    event::String
    mode::Symbol
    contacts::Set{Tuple{Symbol,UInt8}}
    pivot::Union{Nothing,Address}
    tag::UInt8
end

mutable struct FamilyModel
    shape::FamilyShape
    graph::ReadGraph
    choice::Vector{Int}
    pose::FamilyPose
    prior::PublicImage
    ground::UInt8
    cover::BitMatrix
    clear::Set{Tuple{Symbol,UInt8}}
    blocked::Set{Tuple{Symbol,UInt8}}
    support::Vector{String}
    counter::Vector{String}
    moved::Int
    changed::Int
    attached::Bool
    residual::BitSet
    cases::Vector{FamilyTransition}
end

function family_readings(roles,frame)
    rows=FamilyReading[]
    for (b,_) in roles
        b.mixed && continue
        min(b.width,b.height)>2 || continue
        a=rebind_anchor(b,frame)
        holes=filter(s->s[3]!=b.primary,a.stamp)
        length(holes)==1 && first(holes)[1:2]==(0,0) || continue
        signature=Address[(x,y) for (x,y,v) in a.stamp if v==b.primary]
        push!(rows,FamilyReading(a.point,signature,b.primary,only(holes)[3]))
    end
    rows
end

function family_classes(pose::FamilyPose)
    classes=Dict{UInt8,Set{Address}}()
    for (position,key) in zip(pose.locations,pose.keys)
        push!(get!(Set{Address},classes,key),position)
    end
    classes
end

function family_binding(positions)
    Dict(:members=>ReadDatum(positions,:projected,"member-set"))
end

function family_centres(graph,choice,pose)
    points=Dict{UInt8,Address}()
    for (key,positions) in family_classes(pose)
        state=ReadEvaluation(graph,family_binding(positions))
        values=[eval_node!(state,id) for id in choice]
        isempty(values) && return nothing
        allequal(values) && !isnothing(first(values)) || return nothing
        points[key]=first(values)
    end
    points
end

function family_centres_fit(members,hubs)
    pairs=sort!(collect(keys(members)))
    examples=[ReadExample(string(i),family_binding(members[k]),hubs[k].site) for (i,k) in enumerate(pairs)]
    synthesize_read([ReadPort(:members,:sites,:projected)],:site,examples;allowed=SiteAggregates,depth=1)
end

function family_stroke(p,q,inclusive)
    Address[inclusive && r==1//2 || r>1//2 ? hi : lo for (lo,hi,r) in rebind_samples(p,q)]
end

# Infer ink and resolve a tie in the digital segment only where there is
# real evidence outside every visible end support.
function family_segments(frame,pose,hubs,points)
    occupied=Set{Address}()
    for obj in Iterators.flatten((points,values(hubs)))
        push!(occupied,obj.site)
        for xy in obj.form
            push!(occupied,obj.site.+xy)
        end
    end
    candidates=Tuple{UInt8,Bool}[]
    for inclusive in (false,true)
        values_seen=Set{UInt8}()
        for (i,x) in enumerate(pose.locations)
            for p in family_stroke(x,hubs[pose.keys[i]].site,inclusive)
                p in occupied && continue
                push!(values_seen,frame[p[2]+1,p[1]+1])
            end
        end
        length(values_seen)==1 && push!(candidates,(only(values_seen),inclusive))
    end
    isempty(candidates) && return nothing
    allequal(first.(candidates)) ? first(candidates) : nothing
end

function family_propose(roles,frame)
    rows=family_readings(roles,frame)
    isempty(rows) && return nothing
    byform=Dict{Vector{Address},Vector{FamilyReading}}()
    byink=Dict{UInt8,Vector{FamilyReading}}()
    for r in rows
        push!(get!(Vector{FamilyReading},byform,r.form),r)
        push!(get!(Vector{FamilyReading},byink,r.ink),r)
    end
    found=nothing
    for (form,group) in byform
        inks=unique(r.ink for r in group)
        length(inks)==2 || continue
        first_count=count(s->s.ink==first(inks),group)
        selected=findall(r->(r.ink==first(inks) ? first_count : length(group)-first_count)==1,group)
        length(selected)==1 || continue
        pose=FamilyPose([r.site for r in group],[r.key for r in group],only(selected))
        members=family_classes(pose)
        all(s->length(s)>1,values(members)) || continue
        all(k->haskey(byink,k) && length(byink[k])==1,keys(members)) || continue
        hubs=Dict(k=>only(byink[k]) for k in keys(members))
        allequal((h.form,h.key) for h in values(hubs)) || continue
        first_hub=first(values(hubs))
        result=family_centres_fit(members,hubs)
        result.status==:matched || continue
        candidate=family_segments(frame,pose,hubs,group)
        isnothing(candidate) && continue
        wire,inclusive=candidate
        hist=zeros(Int,256)
        for v in frame
            hist[Int(v)+1]+=1
        end
        ground=UInt8(argmax(hist)-1)
        ground==wire && continue
        active=group[only(selected)].ink
        idle=only(filter(!=(active),inks))
        shape=FamilyShape(form,first_hub.form,first_hub.key,active,idle,wire,inclusive)
        isnothing(found) || return nothing
        cover=trues(size(frame))
        for axis in (cover,transpose(cover))
            image=axis===cover ? frame : transpose(frame)
            for i in (1,size(axis,2))
                allequal(view(image,:,i)) && image[1,i]!=ground && fill!(view(axis,:,i),false)
            end
        end
        found=FamilyModel(shape,result.graph,result.solutions,pose,copy(frame),ground,cover,
            Set{Tuple{Symbol,UInt8}}(),Set{Tuple{Symbol,UInt8}}(),String[],String[],0,0,true,BitSet(),FamilyTransition[])
        layer=family_render(found,pose,family_centres(found.graph,found.choice,pose))
        isnothing(layer) && return nothing
        for (x,y) in keys(layer)
            found.prior[y+1,x+1]=ground
        end
    end
    found
end

function family_render(model,pose,centres;overlay=nothing)
    isnothing(centres) && return nothing
    shape=model.shape
    panel=Dict{Address,UInt8}()
    function put(at,v)
        x,y=at
        checkbounds(Bool,model.cover,y+1,x+1) && model.cover[y+1,x+1] && (panel[at]=v)
    end
    for (i,p) in enumerate(pose.locations)
        for at in family_stroke(p,centres[pose.keys[i]],shape.inclusive)
            put(at,shape.wire)
        end
    end
    for (i,p) in enumerate(pose.locations)
        for xy in shape.points
            put(p.+xy,pose.selected==i ? shape.active : shape.idle)
        end
        put(p,pose.keys[i])
    end
    for k in unique(pose.keys)
        p=centres[k]
        if !isnothing(overlay) && k==pose.keys[pose.selected]
            for vote in overlay
                put(vote.target,UInt8(vote.value))
            end
            continue
        end
        for xy in shape.hubs
            put(p.+xy,k)
        end
        put(p,shape.hub_value)
    end
    panel
end

function family_select(model,pose,cmd)
    xy=cmd[2:3]
    form=model.shape.points
    ix,ax=extrema(first,form)
    iy,ay=extrema(last,form)
    choices=Int[]
    for (i,p) in enumerate(pose.locations)
        dx,dy=xy.-p
        ix<=dx<=ax && iy<=dy<=ay && push!(choices,i)
    end
    isempty(choices) ? nothing : first(choices)
end

function family_plan(model,pose,cmd,mode)
    mode==:hold && return pose
    if mode==:switch
        i=family_select(model,pose,cmd)
        return isnothing(i) ? nothing : FamilyPose(pose.locations,pose.keys,i)
    end
    positions=copy(pose.locations)
    positions[pose.selected]=cmd[2:3]
    FamilyPose(positions,pose.keys,pose.selected)
end

function family_colours(model,frame,cmd)
    touched=Set{Tuple{Symbol,UInt8}}()
    proposal=family_plan(model,model.pose,cmd,:move)
    function sample(shape,origin,form)
        for delta in form
            x,y=origin.+delta
            checkbounds(Bool,frame,y+1,x+1) || continue
            push!(touched,(shape,model.prior[y+1,x+1]))
        end
    end
    sample(:point,cmd[2:3],model.shape.points)
    centres=family_centres(model.graph,model.choice,proposal)
    if !isnothing(centres)
        k=proposal.keys[proposal.selected]
        at=centres[k]
        sample(:hub,at,model.shape.hubs)
        sample(:interior,at,((0,0),))
    end
    filter!(x->last(x)!=model.ground,touched)
    touched
end

function family_mode(model,frame,cmd)
    i=family_select(model,model.pose,cmd)
    if !isnothing(i)
        return model.pose.selected==i ? :hold : :switch
    end
    touched=family_colours(model,frame,cmd)
    any(c->c in model.blocked && c ∉ model.clear,touched) ? :hold : :move
end

function family_background!(model,prior,old,after,new)
    # Only uncovered public input is eligible as an underlay. Release is
    # observed before using it again.
    for at in keys(new)
        haskey(old,at) && continue
        x,y=at
        model.prior[y+1,x+1]=prior[y+1,x+1]
    end
    for at in keys(old)
        haskey(new,at) && continue
        x,y=at
        model.prior[y+1,x+1]=after[y+1,x+1]
    end
end

function family_cast(model,frame,cmd,mode=family_mode(model,frame,cmd))
    first=family_centres(model.graph,model.choice,model.pose)
    isnothing(first) && return nothing
    next=family_plan(model,model.pose,cmd,mode)
    isnothing(next) && return nothing
    final=family_centres(model.graph,model.choice,next)
    isnothing(final) && return nothing
    old=family_render(model,model.pose,first)
    overlay=mode==:move ? family_overlay(model,frame,cmd,first) : nothing
    mode==:move && isnothing(overlay) && return nothing
    new=family_render(model,next,final;overlay)
    dst=copy(new)
    for p in keys(old)
        get!(dst,p,model.prior[p[2]+1,p[1]+1])
    end
    for (p,v) in old
        get(new,p,nothing)==v && (dst[p]=frame[p[2]+1,p[1]+1])
    end
    (;next,mode,old,new,dst,overlay,first,final)
end

# Candidate poses must explain the visible foreground. A failure outside
# those positions can affect the background, but cannot by itself move a hub.
function family_fit!(model,before,cmd,after,event)
    pose=model.pose
    best=typemax(Int)
    trials=NamedTuple[]
    modes=(:hold,:switch,:move)
    for mode in modes
        q=family_plan(model,pose,cmd,mode)
        isnothing(q) && continue
        mode==:switch && pose.selected==q.selected && continue
        for id in model.choice
            old=family_render(model,pose,family_centres(model.graph,[id],pose))
            new=family_render(model,q,family_centres(model.graph,[id],q))
            (isnothing(old) || isnothing(new)) && continue
            diff=count(p->after[p[1][2]+1,p[1][1]+1]!=p[2],new)
            if diff<best
                empty!(trials)
                best=diff
            end
            diff==best && push!(trials,(;mode,id,q,old,new))
        end
    end
    isempty(trials) && return false
    t=first(trials)
    all(r->r.mode==t.mode,trials) || return false
    (;mode,q,old,new)=t
    3best<length(new) || return false
    touched=family_colours(model,before,cmd)
    probe=family_plan(model,pose,cmd,:move)
    sites=family_centres(model.graph,[t.id],probe)
    tag=pose.keys[pose.selected]
    pivot=isnothing(sites) ? nothing : sites[tag]
    push!(model.cases,FamilyTransition(event,mode,touched,pivot,tag))
    if family_mode(model,before,cmd)!=mode
        push!(model.counter,event)
    end
    if mode==:move
        model.moved+=1
        union!(model.clear,touched)
    elseif mode==:hold && isnothing(family_select(model,pose,cmd))
        union!(model.blocked,touched)
    elseif mode==:switch
        model.changed+=1
    end
    h=size(before,1)
    for i in eachindex(before)
        before[i]==after[i] && continue
        p=((i-1)÷h,(i-1)%h)
        haskey(old,p) || haskey(new,p) || push!(model.residual,i)
    end
    family_background!(model,before,old,after,new)
    push!(model.support,event)
    model.pose=q
    model.choice=unique(t.id for t in trials)
    true
end

function family_transfer!(model,memory)
    isnothing(memory) && return
    size(model.cover)==size(memory.cover) || return
    a,b=model.shape,memory.shape
    all(f->getfield(a,f)==getfield(b,f),fieldnames(FamilyShape)) && model.ground==memory.ground || return
    for name in (:clear,:blocked,:support,:counter,:moved,:changed,:residual,:cases)
        setfield!(model,name,copy(getfield(memory,name)))
    end
end

function family_context(memory,roles,frame,adjacent)
    old=memory.family
    adjacent && !isnothing(old) && old.attached && return old
    model=family_propose(roles,frame)
    isnothing(model) || family_transfer!(model,old)
    model
end

function family_observe!(memory,roles,before,cmd,after,event,adjacent)
    model=family_context(memory,roles,before,adjacent)
    if !isnothing(model) && family_fit!(model,before,cmd,after,event)
        memory.family=model
    elseif !isnothing(memory.family)
        memory.family.attached=false
    end
end

function family_prediction(memory,frame,cmd,clock)
    first(cmd)==6 && !isnothing(memory.family) || return nothing
    adjacent=frame==memory.observed
    roles=adjacent ? memory.roles : rebind_roles(rebind_bodies(frame))
    model=family_context(memory,roles,frame,adjacent)
    isnothing(model) && return nothing
    pred=family_cast(model,frame,cmd)
    isnothing(pred) && return nothing
    pred.mode==:move && model.moved==0 && return nothing
    pred.mode==:switch && model.changed==0 && return nothing
    length(model.support)>=2 || return nothing
    (;model,pred,cmd)
end

function family_commit(frame,candidate,body,clock,bindings,equalize,records)
    (;model,pred)=candidate
    h=size(frame,1)
    proposed=Dict(p=>v for (p,v) in pred.dst if get(clock,p[1]*h+p[2]+1,-1)<0)
    writes=RebindWrite[(0,x,y,Int(frame[y+1,x+1]),Int(v)) for ((x,y),v) in proposed if frame[y+1,x+1]!=v]
    held=RebindWrite[(0,x,y,Int(v),Int(v)) for ((x,y),v) in proposed if frame[y+1,x+1]==v]
    _,agreement=apply_rebinding(frame,body,writes,equalize;held)
    rebind_note!(bindings,:family,:issued,records;frame,proposal=proposed,
        support=[(;event) for event in model.support],conflict=[(;event) for event in model.counter])
    result=Edit[Base.tail(e) for e in writes]
    for e in body
        x,y=e
        x*h+y+1 in model.residual && !haskey(pred.dst,(x,y)) && push!(result,e)
    end
    proof=family_proof(model,pred,frame,candidate.cmd)
    result,agreement,(;mode=pred.mode,sources=copy(model.support),family=proof)
end

# Compose the discovered aggregate with a substitution of one public
# command parameter. This program is independent of the number of members.
function family_program(graph,id)
    p=ReadPort
    g=ReadGraph(p(:positions,:sites,:projected),p(:held_point,:site,:projected),
        p(:issued,:command),p(:support,:sites,:projected),p(:label,:colour,:projected),
        p(:interior,:colour,:projected),p(:observed,:truth))
    rest=compose_read!(g,:difference,1,compose_read!(g,:single,2))
    click=compose_read!(g,:click,3)
    updated=compose_read!(g,:union,rest,compose_read!(g,:single,click))
    previous=bind_read!(g,graph,id,Dict(:members=>1))
    next=bind_read!(g,graph,id,Dict(:members=>updated))
    offset=compose_read!(g,:offset,next,previous)
    carried=compose_read!(g,:arrows,4,offset)
    core=compose_read!(g,:replicate,previous,compose_read!(g,:single,next))
    rules=[LocalChange(:internal,7,carried,5),LocalChange(:centre,7,core,6)]
    ChangeProgram(g,[rules],7)
end

function family_overlay(model,frame,cmd,centres)
    pose=model.pose
    member=pose.locations[pose.selected]
    label=pose.keys[pose.selected]
    parts=family_classes(pose)[label]
    old=centres[label]
    footprint=Set{Address}(old.+xy for xy in model.shape.hubs)
    project(x)=ReadDatum(x,:projected,"observed-layout")
    vals=Dict(:positions=>project(parts),:held_point=>project(member),
        :issued=>ReadDatum(cmd,:before,"issued-command"),
        :support=>project(footprint),:label=>project(Int(label)),
        :interior=>project(Int(model.shape.hub_value)),:observed=>ReadDatum(true,:before,"layout"))
    # All unresolved first-order alternatives have already been compared on
    # the requested locations. They lead to this same relation.
    program=family_program(model.graph,first(model.choice))
    outcome=execute_changes(program,frame,vals;max_windows=1)
    outcome.status==:stopped || return nothing
    first(outcome.paths).votes
end

function family_proof(model,pred,frame,cmd)
    (;shape,pose)=model
    active=pose.selected
    hub=pose.keys[active]
    votes=isnothing(pred.overlay) ? MemberVote[] : pred.overlay
    programs=[String(first(model.graph.ops[id-length(model.graph.ports)])) for id in model.choice]
    contacts=family_colours(model,frame,cmd)
    blockers=intersect(contacts,setdiff(model.blocked,model.clear))
    conditions=[(String(k),Int(v),first(c.event for c in model.cases if c.mode==:hold && (k,v) in c.contacts))
        for (k,v) in sort!(collect(blockers))]
    (;version=1,programs,conditions,anchors=pose.locations,tags=Int.(pose.keys),
        selected=active,updated=pred.next.selected,points=shape.points,hubs=shape.hubs,
        previous=pred.first[hub],result=pred.final[hub],interior=Int(shape.hub_value),
        links=[(v.source...,v.target...,v.value) for v in votes],
        observed=(length(model.support),length(model.counter)),size=size(frame))
end
