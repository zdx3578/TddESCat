# A pre-action comparison of the current support with earlier paid views.
# The labels describe those pixels, not the identity of a moving object.
const TRANSITION_COLUMNS=(:support,:peers,:port,:contact,:previous,:two_back)
const TransitionKey=NTuple{6,Int}
const TransitionAddress=Tuple{Int,Int,TransitionKey,Symbol}
const TransitionSite=Tuple{String,String,Pixel}

mutable struct TransitionHistory
    game::String
    before::String
    window::Vector{NamedTuple}
    pending::Union{Nothing,String}
    payments::Dict{String,NamedTuple}
    events::Set{String}
end
TransitionHistory(game,before)=TransitionHistory(game,before,NamedTuple[],nothing,Dict(),Set())

function support_transition(frame,cells)
    changed=count(((x,y,c),)->frame[y+1,x+1]!=c,cells)
    return changed==0 ? 1 : changed==length(cells) ? 3 : 2
end

function transition_key(role,cells,frame,code,window)
    h,w=size(frame)
    x0,x1=extrema(first,cells)
    y0,y1=extrema(c->c[2],cells)
    n=length(cells)
    shape=n==1 ? 1 : x0==x1 || y0==y1 ? 2 : n==(x1-x0+1)*(y1-y0+1) ? 3 : 4
    support=shape+4*(2n>h*w)
    peers=1+min(length(role.axes.attribute.known),2)
    edge=x0==0 || y0==0 || x1==w-1 || y1==h-1
    contact=1+min(length(role.axes.object.known),3)+4edge
    earlier=length(window)
    port=earlier==0 ? 0 : window[end].code==code ? 1 : window[end].code==6 ? 2 : 3
    previous=earlier==0 ? 0 : support_transition(window[end].frame,cells)
    past=earlier<2 ? 0 : support_transition(window[end-1].frame,cells)
    return (support,peers,port,contact,previous,past)
end

function transition_inputs!(state,request,frame,scene=rebind_scene(frame))
    request.game==state.game && request.before==state.before || error("Detached transition input")
    code=request.action["id"]
    guard_command(code) || error("An isolated command cannot offer a transition")
    parents=[w.event for w in state.window]
    binding=map(request.roles) do role
        x,y=role.site
        member=scene.roles[scene.labels[y+1,x+1]]
        role.site==member.origin .+ member.point && role.shape==member.key &&
            length(role.history)>=length(parents) && role.history[end-length(parents)+1:end]==parents ||
            error("Wrong pre-action support or history")
        (;role.site,role.key,columns=transition_key(role,member.cells,frame,code,state.window))
    end
    allunique(r.site for r in binding) && !isempty(binding) || error("Repeated or absent transition support")
    # A family-independent fingerprint also excludes identical public views
    # carried under a different game or session name.
    view=semantic_hash((size(frame),frame_key(frame)))
    views=String[[w.view for w in state.window];view]
    ancestry=[w.root for w in state.window]
    packet=(;request.game,request.root,request.before,request.action,parents,ancestry,views,binding)
    seal=response_digest(packet)
    isnothing(state.pending) || state.pending==seal || error("Outstanding transition input changed")
    haskey(state.payments,request.root) && error("Already settled transition")
    state.pending=seal
    return packet
end

function settle_transition_inputs!(state,packet,frame,rows,group)
    stamp=response_digest(packet)
    event=first(rows).event
    all(r->r.root==packet.root && r.game==packet.game && r.event==event && r.before==packet.before &&
        r.action==packet.action && (isnothing(r.value) || r.value in REBINDING_OUTCOMES),rows) &&
        length(rows)==length(packet.binding) &&
        all(b.site==r.role.site && b.key==r.role.key for (b,r) in zip(packet.binding,rows)) &&
        semantic_hash((size(frame),frame_key(frame)))==last(packet.views) ||
        error("Moved transition observation")
    receipt=(;event,group,stamp,values=[r.value for r in rows])
    if haskey(state.payments,packet.root)
        old=state.payments[packet.root]
        stamp==old.stamp && old.receipt==receipt || error("Conflicting transition receipt")
        return receipt
    end
    state.pending==stamp && state.before==packet.before && event!=state.before && event ∉ state.events ||
        error("Transition was not issued exactly once")
    valid=all(v->!isnothing(v),receipt.values)
    valid || all(isnothing,receipt.values) || error("Inconsistent role boundary")
    if valid && event==group
        length(state.window)==2 && popfirst!(state.window)
        push!(state.window,(;event,packet.root,code=packet.action["id"],view=last(packet.views),frame=copy(frame)))
    else
        empty!(state.window)
    end
    state.pending=nothing
    state.before=event
    push!(state.events,event)
    state.payments[packet.root]=(;stamp,receipt=deepcopy(receipt))
    return receipt
end

function transition_boundary!(state,before,event)
    isnothing(state.pending) && before==state.before && before!=event && event ∉ state.events ||
        error("Wrong transition boundary")
    empty!(state.window)
    state.before=event
    push!(state.events,event)
end

# Retain route-specific negative evidence and bind a proof to the ordered
# catalogue. An ordinal is meaningful only with the catalogue digest.
function transition_rows(packet,receipt)
    receipt.stamp==response_digest(packet) && length(packet.binding)==length(receipt.values) ||
        error("Missing transition outcome")
    receipt.group==receipt.event && !isempty(packet.parents) && all(!isnothing,receipt.values) ||
        return NamedTuple[]
    return [(;packet.game,packet.root,packet.before,packet.parents,packet.ancestry,packet.views,receipt.event,receipt.group,
        point=packet.action["id"]==6,b.site,b.columns,value) for (b,value) in zip(packet.binding,receipt.values)]
end

struct TransitionLibrary
    target::String
    rows::Vector{NamedTuple}
    postings::Dict{Tuple{Int,Int},BitSet}
    labels::Dict{Symbol,BitSet}
    aliases::Dict{String,BitSet}
    catalog::String
    plans::Dict{Tuple{Int,Bool,TransitionKey},NamedTuple}
    partitions::Dict{Vector{Int},Int}
end

function transition_library(target,training;withdrawn=Set{Tuple{String,String}}())
    index=Dict{TransitionSite,NamedTuple}()
    owners=Dict{String,String}()
    sources=Dict{String,String}()
    invalid=Set{Tuple{String,String}}((order_game(g),id) for (g,id) in withdrawn)
    for r in training
        order_game(r.game)!=order_game(target) || throw(ArgumentError("Training contains target family"))
        1<=length(r.parents)<=2 && r.before==last(r.parents) && r.group==r.event &&
            length(r.ancestry)==length(r.parents) && allunique([r.ancestry;r.root]) &&
            allunique([r.parents;r.event]) && length(r.views)==length(r.parents)+1 &&
            r.columns isa TransitionKey && all(1<=r.columns[i]<=n for (i,n) in enumerate((8,3,3,8,3))) &&
            0<=r.columns[6]<=3 && (r.columns[6]!=0)==(length(r.parents)==2) &&
            r.point isa Bool && r.value in REBINDING_OUTCOMES || error("Invalid transition ancestry")
        family=String(order_game(r.game))
        for (id,root) in zip([r.parents;r.event],[r.ancestry;r.root])
            get!(owners,id,root)==root || error("Source event has two roots")
            (family,id) in invalid && push!(invalid,(family,root))
        end
        for token in [r.views;r.parents;r.ancestry;r.event;r.root]
            get!(sources,token,family)==family || error("Source families share confirmation ancestry or public frames")
        end
        address=(order_game(r.game),r.root,r.site)
        old=get!(index,address,r)
        (old.columns,old.views,old.value,old.point)==(r.columns,r.views,r.value,r.point) ||
            error("Repeated transition disagrees")
    end
    rows=NamedTuple[]
    for key in sort!(collect(keys(index)))
        r=index[key]
        any(id->(order_game(r.game),id) in invalid,[r.ancestry;r.root]) || push!(rows,r)
    end
    postings=Dict{Tuple{Int,Int},BitSet}()
    labels=Dict(y=>BitSet() for y in REBINDING_OUTCOMES)
    aliases=Dict{String,BitSet}()
    for (i,r) in enumerate(rows)
        push!(get!(BitSet,postings,(0,Int(r.point))),i)
        for (k,x) in enumerate(r.columns)
            x>0 && push!(get!(BitSet,postings,(k,x)),i)
        end
        push!(labels[r.value],i)
        for token in [r.views;r.parents;r.ancestry;r.event;r.root]
            push!(get!(BitSet,aliases,token),i)
        end
    end
    TransitionLibrary(target,rows,postings,labels,aliases,response_digest(rows),Dict(),Dict())
end

function transition_domain(lib,packet)
    lib.target==packet.game || error("Foreign transition reader")
    withheld=BitSet()
    for token in [packet.views;packet.parents;packet.ancestry;packet.before;packet.root]
        haskey(lib.aliases,token) && union!(withheld,lib.aliases[token])
    end
    point=packet.action["id"]==6
    domain=setdiff(get(lib.postings,(0,Int(point)),BitSet()),withheld)
    partition=get!(lib.partitions,collect(withheld),length(lib.partitions)+1)
    return (;domain,partition,point)
end

# A pure answer needs two distinct source families. A projection is
# inclusion-minimal iff each one-column deletion has an opposing row.
# A specialization cannot add families or resolve a missing observation.
function transition_plan!(lib,domain,columns)
    cache=(domain.partition,domain.point,columns)
    get!(lib.plans,cache) do
        if columns[5]==0
            return (;status=:missing_history,proofs=NamedTuple[],visited=0)
        end
        parents=Dict{Int,BitSet}()
        proofs=NamedTuple[]
        visited=0
        available=sum(1<<(i-1) for i in 1:6 if columns[i]>0;init=0)
        for mask in 0:available
            mask & available==mask || continue
            # Only enter a more specific conjunction when *all* parents
            # remained mixed with enough independent sources.
            if mask==0
                hits=domain.domain
            else
                all(k->!isodd(mask>>(k-1)) || haskey(parents,mask ⊻ (1<<(k-1))),1:6) || continue
                k=trailing_zeros(mask)+1
                hits=intersect(parents[mask ⊻ (1<<(k-1))],get(lib.postings,(k,columns[k]),BitSet()))
            end
            visited+=1
            length(hits)>1 || continue
            firstgame=order_game(lib.rows[first(hits)].game)
            any(i->order_game(lib.rows[i].game)!=firstgame,hits) || continue
            value=lib.rows[first(hits)].value
            if !issubset(hits,lib.labels[value])
                parents[mask]=hits
                continue
            end
            opposite=[first(setdiff(parents[mask ⊻ (1<<(k-1))],lib.labels[value]))
                for k in 1:6 if isodd(mask>>(k-1))]
            origins=sort!(unique([order_game(lib.rows[i].game) for i in hits]))
            roots=length(Set(lib.rows[i].root for i in hits))
            evidence=semantic_hash(collect(hits))
            push!(proofs,(;mask,value,origins,roots,n=length(hits),evidence,opposite))
        end
        status=!isempty(proofs) ? :proposed : isempty(domain.domain) ? :no_source :
            isempty(parents) ? :insufficient_families : :unresolved
        return (;status,proofs,visited)
    end
end

const TRANSITION_PROGRAM=(;version=1,columns=TRANSITION_COLUMNS,minimum_families=2,
    source_sha256=bytes2hex(sha256(read(joinpath(@__DIR__,"RoleTransitions.jl")))))

function transition_study(library;book=KnowledgeAdmissions())
    target=library.target
    families=sort!(unique([order_game(r.game) for r in library.rows]))
    data=(;version=1,library.catalog,rows=length(library.rows),families)
    program=knowledge_source(:program,"TddESCat/RoleTransitions.jl#transition_plan!",1,0,TRANSITION_PROGRAM;
        inputs=(:history,:sources),output=:role_predictions,premises=(:held_out,:bound))
    install_knowledge!(book,program)
    prior=receipt=nothing
    if !isempty(families)
        prior=knowledge_source(:experience,"public-transition/"*data.catalog,1,0,data;
            premises=(:held_out,:independent),inputs=(:target,),output=:source_index,
            groups=["family/"*g for g in families],distance=1)
        install_knowledge!(book,prior)
        receipt=read_knowledge!(_->data.catalog,book,prior,data,(;target);purpose=:prior,
            reader="transition_library",at=0,inputs=(:target,),output=:source_index,
            groups=["family/"*order_game(target)],
            verify=x->(;held_out=order_game(x.target) ∉ data.families,independent=all(r->r.group==r.event,library.rows)))
    end
    manifest=(;target,program,prior,receipt,data)
    return (;library,book,manifest,retired=Dict{TransitionAddress,Set{String}}(),
        pending=Dict{String,String}(),payments=Dict{String,NamedTuple}())
end

function transition_address(code,columns,proof)
    projected=ntuple(i->isodd(proof.mask>>(i-1)) ? columns[i] : 0,6)
    return (code,proof.mask,projected,proof.value)
end

function transition_vote(study,domain,code,columns)
    plan=transition_plan!(study.library,domain,columns)
    proofs=map(plan.proofs) do p
        address=transition_address(code,columns,p)
        removed=sort!(collect(get(study.retired,address,Set{String}())))
        merge(p,(;removed))
    end
    choices=unique([p.value for p in proofs if isempty(p.removed)])
    status=plan.status!=:proposed ? plan.status : isempty(choices) ? :withdrawn :
        length(choices)>1 ? :conflict : :probe
    expected=status==:probe ? only(choices) : nothing
    return (;status,expected,proofs,plan.visited)
end

function transition_trial!(study,state,packet)
    state.pending==response_digest(packet) && state.game==packet.game && state.before==packet.before ||
        error("Transition trial was not frozen")
    (;library,manifest,book)=study
    prior=manifest.receipt
    domain=transition_domain(library,packet)
    usable=!isnothing(prior) && prior.status==:read && prior.value==library.catalog
    now=length(study.payments)+1
    reads=String[packet.before;packet.parents;packet.ancestry]
    usable && push!(reads,prior.receipt.id)
    answer=Ref{Any}(nothing)
    input=(;packet,catalog=library.catalog)
    verify(x)=(;held_out=usable && order_game(x.packet.game) ∉ manifest.data.families,
        bound=x.packet.game==manifest.target && !isempty(x.packet.binding))
    call=read_knowledge!(book,manifest.program,TRANSITION_PROGRAM,input;purpose=:computation,reader="role_transitions",
        at=now,inputs=(:history,:sources),output=:role_predictions,reads,verify) do x
        answer[]=[transition_vote(study,domain,packet.action["id"],b.columns) for b in x.packet.binding]
        return response_digest(answer[])
    end
    votes=call.status==:read ? answer[] : nothing
    offer=(;packet,call,votes,eligible=length(domain.domain))
    stamp=response_digest(offer)
    !haskey(study.payments,packet.root) && (isempty(study.pending) || haskey(study.pending,packet.root)) &&
        get!(study.pending,packet.root,stamp)==stamp || error("Changed or repeated transition offer")
    return offer
end

function transition_paid!(study,state,offer,receipt)
    (;packet,call,votes)=offer
    root=packet.root
    stamp=response_digest(offer)
    payment=response_digest(receipt)
    original=get(state.payments,root,nothing)
    !isnothing(original) && original.receipt==receipt && original.stamp==receipt.stamp ||
        error("Unconfirmed or substituted transition payment")
    if haskey(study.payments,root)
        prior=study.payments[root]
        stamp==prior.stamp && payment==prior.payment || error("Changed paid transfer")
        return deepcopy(prior.feedback)
    end
    get(study.pending,root,nothing)==stamp && receipt.stamp==response_digest(packet) &&
        all(v->isnothing(v) || v in REBINDING_OUTCOMES,receipt.values) &&
        length(packet.binding)==length(receipt.values) ||
        error("Detached transition offer")
    bound=receipt.event==receipt.group
    live=!isnothing(votes) && call.receipt.id ∉ study.book.index.invalid
    code=packet.action["id"]
    withdrawals=Tuple{Int,Int}[]
    if live && bound
        for (i,v) in enumerate(votes)
            value=receipt.values[i]
            isnothing(value) && continue
            for (j,p) in enumerate(v.proofs)
                isempty(p.removed) && p.value!=value && push!(withdrawals,(i,j))
            end
        end
    end
    for (i,j) in withdrawals
        address=transition_address(code,packet.binding[i].columns,votes[i].proofs[j])
        push!(get!(Set{String},study.retired,address),receipt.event)
    end
    feedback=(;root,receipt,bound,live,withdrawals)
    study.payments[root]=(;stamp,payment,feedback=deepcopy(feedback))
    delete!(study.pending,root)
    return feedback
end
