# A paid prefix can be read as an external prior. The application has no
# control path. Calls are sealed before the target receipt becomes visible.
const ORDER_PROGRAM=(;inputs=(:roles,:prior),output=:hypotheses,
    procedure=:transfer_proposal,version=1,domain=REBINDING_SCHEMA,
    source_sha256=bytes2hex(sha256(read(joinpath(@__DIR__,"OrderTransfer.jl")))))
const ORDER_LEMMA=(;property=:projection_single_valued_on_matches,version=1,
    premises=(:same_binding,:all_hits,:one_value))
const ORDER_QUESTION=(;problem=:find_disagreement_with_retention,version=1)

# A public action can occur without earning an independent confirmation.
# Its position in time is still real. Rebuild the mechanism axis from the
# confirmed rows only, never from the labels cached by the raw prefix reader.
const OrderWitnesses=Dict{Tuple{String,String,Int,String},Set{Symbol}}

function remember_order!(witnesses,r)
    isnothing(r.value) && return
    address=(r.game,r.role.key,r.action["id"],r.event)
    push!(get!(Set{Symbol},witnesses,address),r.value)
end

function confirmed_role(witnesses,game,action,before,role;invalid=nothing)
    history=role.history
    allunique(history) && (isempty(history) || last(history)==before) ||
        error("Unrelated temporal prefix at a role binding")
    code=action["id"]
    answers=Set{Symbol}()
    reads=String[]
    for event in history
        !isnothing(invalid) && event in invalid && continue
        evidence=get(witnesses,(game,role.key,code,event),nothing)
        isnothing(evidence) && continue
        union!(answers,evidence)
        push!(reads,event)
    end
    witnesses_only=[(role.kind,"focus",String(v)) for v in answers]
    mechanism=order_value(REBINDING_VIEWS.mechanism,REBINDING_SCHEMA*"mechanism",
        witnesses_only;possible=isempty(reads) ? nothing : witnesses_only)
    return merge(role,(;axes=merge(role.axes,(;mechanism)),reads=sort!(reads)))
end

function order_evidence_row(r)
    axes=map(v->order_finite(v) ? v.known : nothing,values(r.role.axes))
    return (;r.game,r.root,r.event,r.group,r.role.key,r.role.site,axes,r.value,
        r.before,r.action,r.role.history,r.role.reads)
end

function order_prior(target,training;invalid=Set{Tuple{String,String}}())
    candidates=NamedTuple[]
    missing=repeated=0
    rejected=copy(invalid)
    events=Dict{Tuple{String,String},Tuple}()
    for r in training
        order_game(r.game)!=order_game(target) || throw(ArgumentError("Target family cannot train a prior"))
        key=(r.game,r.event)
        identity=(r.root,r.before,r.action,get(r,:group,nothing))
        get!(events,key,identity)==identity || error("One source event described two different interventions")
        r.event!=r.before && r.event ∉ r.role.history || error("Role forecast includes its own label")
        (r.game,r.root) in invalid && push!(rejected,key)
        if !(get(r,:group,nothing) isa String) || isempty(r.group)
            missing+=1
        elseif r.group!=r.event
            repeated+=1
        else
            push!(candidates,r)
        end
    end
    # Withdrawing the root of an action also removes its use in a later
    # temporal prefix. Do this before deriving classes or applying a vote.
    usable=filter(candidates) do r
        (r.game,r.event) ∉ rejected && (r.game,r.before) ∉ rejected &&
            all(id->(r.game,id) ∉ rejected,r.role.history)
    end
    witnesses=OrderWitnesses()
    for row in usable
        remember_order!(witnesses,row)
    end
    foreign=[merge(r,(role=confirmed_role(witnesses,r.game,r.action,r.before,r.role),)) for r in usable]
    library=order_transfer_library(target,foreign;invalid=rejected)
    records=sort!([r for rs in values(library.rows) for r in rs];by=r->(r.root,r.role.site))
    identities=sort!(unique([order_game(r.game) for r in records]))
    material=(;version=2,domain=REBINDING_SCHEMA,
        catalog=response_digest(order_evidence_row.(records)),rows=length(records),families=identities)
    return (;library,material,missing,repeated,records)
end

function order_study(target,training;invalid=Set{Tuple{String,String}}(),book=KnowledgeAdmissions())
    imported=order_prior(target,training;invalid)
    data=imported.material
    program=knowledge_source(:program,"TddESCat/OrderTransfer.jl#transfer_proposal",1,0,ORDER_PROGRAM;
        premises=(:pinned,:bound),inputs=ORDER_PROGRAM.inputs,output=ORDER_PROGRAM.output)
    theorem=knowledge_source(:theorem,"TddESCat/OrderKnowledge.jl#projection",1,0,ORDER_LEMMA;
        premises=ORDER_LEMMA.premises,inputs=(:role,:hits),output=:single_value)
    advice=knowledge_source(:advice,"v21/role-change-vs-retention",1,0,ORDER_QUESTION;
        premises=(:readable,:disagreement),inputs=(:proposal,),output=:role_question)
    for entry in (program,theorem,advice)
        install_knowledge!(book,entry)
    end
    prior=if !isempty(data.families)
        # Distance counts crossings of a game-family boundary. No metric of
        # visual similarity or assumption about matching action ids is used.
        entry=knowledge_source(:experience,"public-order/"*data.catalog,1,0,data;
            premises=(:held_out,:prefixes,:confirmation),inputs=(:target,),output=:source_index,
            groups=["family/"*g for g in data.families],distance=1)
        install_knowledge!(book,entry)
        entry
    end
    input=(;target)
    receipt=if !isnothing(prior)
        proof(x)=(held_out=order_game(x.target) ∉ data.families,
            prefixes=allunique([(r.root,r.role.site) for r in imported.records]),
            confirmation=all(r->r.group==r.event,imported.records))
        read_knowledge!(x->data.catalog,book,prior,data,input;purpose=:prior,reader="order_transfer_library",
            at=0,inputs=(:target,),output=:source_index,verify=proof,groups=("family/"*order_game(target),))
    end
    approved=!isnothing(receipt) && receipt.status==:read
    library=approved ? imported.library : order_transfer_library(target,())
    manifest=(;version=2,target,data,imported.missing,imported.repeated,program,theorem,advice,prior,receipt)
    return (;library,book,manifest,witnesses=OrderWitnesses(),local_rows=Dict{Tuple,Vector{NamedTuple}}(),
        pending=Dict{String,NamedTuple}(),events=Dict{String,String}(),
        payments=Dict{String,NamedTuple}())
end

# Recheck all exact hits on the original binding. A minimal projection by
# itself cannot certify coverage of the target or resolve a disagreement.
function verify_order_projection(library,role,proposal)
    rows=get(library.rows,role.key,())
    active=[h for h in proposal.hypotheses if isempty(h.withdrawn)]
    same_binding=proposal.key==role.key && proposal.site==role.site
    # Reconstruct the domain independently of the program's candidate list.
    candidates=[i for (i,r) in pairs(rows) if !isnothing(r.value) &&
        !any(x->x in (:strictly_coarser,:incomparable),rebinding_comparison(r.role,role))]
    all_hits=!isempty(active) && candidates==proposal.compatible
    one_value=!isnothing(proposal.expected)
    for h in active
        hits=Int[]
        for i in candidates
            peer=rows[i].role
            all(k->order_finite(peer.axes[k]) && order_finite(role.axes[k]) &&
                peer.axes[k].known==role.axes[k].known,h.key) && push!(hits,i)
        end
        all_hits &= !isempty(hits) && hits==h.hits
        one_value &= all(i->rows[i].value==proposal.expected==h.value,hits)
    end
    return (;same_binding,all_hits,one_value)
end

# A local comparison uses the actual port, site and relative neighborhood.
# Collapse confirmations before reading a value, including disagreeing peers.
function order_local_key(role,code)
    return (role.key,code,role.site,response_digest([role.axes[k].known for k in 1:4]))
end
function order_local_answer(study,role,code)
    rows=get(study.local_rows,order_local_key(role,code),())
    seen=[r for r in rows if r.event in role.history && r.event ∉ study.book.index.invalid &&
        r.group ∉ study.book.index.invalid]
    values=unique([r.value for r in seen])
    groups=sort!(unique(String[r.group for r in seen]))
    status=isempty(values) ? :unseen : length(values)==1 ? :observed : :ambiguous
    return (;groups,status,value=status==:observed ? only(values) : nothing)
end

function order_claim(study,role,proposal,source,code,root,before,sequence)
    (;library,manifest,book)=study
    baseline=order_local_answer(study,role,code)
    bind=(;root,role.key,role.site)
    test=if !isnothing(proposal.expected) && !isnothing(source)
        claim=(;bind,proposal.expected,addresses=[h.address for h in proposal.hypotheses if isempty(h.withdrawn)])
        read_knowledge!(q->q.expected,book,manifest.theorem,ORDER_LEMMA,claim;
            purpose=:deduction,reader="order_projection",at=sequence,inputs=(:role,:hits),output=:single_value,
            verify=_ -> verify_order_projection(library,role,proposal),reads=[source.id])
    end
    external=isnothing(test) || test.status!=:read ? nothing : test.value
    # Preserve the local answer when an external suggestion is missing.
    # A disagreement opens a question and removes the combined prediction.
    conflict=!isnothing(external) && !isnothing(baseline.value) && external!=baseline.value
    combined=conflict ? nothing : isnothing(baseline.value) ? external : baseline.value
    question=if !isnothing(external)
        issue=(;bind,external,local_value=baseline.value)
        read_knowledge!(q->q.bind,book,manifest.advice,ORDER_QUESTION,issue;
            purpose=:question,reader="order_disagreement",at=sequence,inputs=(:proposal,),output=:role_question,
            verify=q->(;readable=q.external in REBINDING_OUTCOMES,
                disagreement=q.external!=:retained || conflict),reads=[test.receipt.id;baseline.groups;before])
    end
    return (;role.key,role.site,baseline,external,combined,conflict,test,question)
end

# The paid role must be the role frozen before intervention. Use the raw
# binding here, before the confirmed mechanism is derived from that input.
order_seal(roles)=response_digest([(;r.key,r.site,r.origin,r.shape,r.point,r.kind,r.reads,r.history,
    axes=map(v->(;v.domain,v.known,v.possible),values(r.axes))) for r in roles])

function propose_order_study(study,request,sequence)
    (;manifest,library,book)=study
    request.game==library.target && sequence isa Int && sequence>0 ||
        throw(ArgumentError("Foreign order trial or missing cutoff"))
    haskey(study.payments,request.root) && error("Repeated paid role study")
    sequence==length(study.payments)+1 && (isempty(study.pending) || haskey(study.pending,request.root)) ||
        error("Order trial skipped its predecessor")
    seal=order_seal(request.roles)
    roles=[confirmed_role(study.witnesses,request.game,request.action,request.before,r;invalid=book.index.invalid)
        for r in request.roles]
    request=merge(request,(;roles))
    prior=manifest.receipt
    usable=!isnothing(prior) && prior.status==:read
    argument=(;request.root,request.before,request.action,request.game,
        bindings=[(;r.key,r.site,r.history,r.reads,axes=map(v->order_finite(v) ? v.known : nothing,values(r.axes)))
            for r in request.roles],catalog=manifest.data.catalog)
    verify(x)=(pinned=usable && prior.value==x.catalog,bound=x.game==manifest.target && !isempty(x.bindings))
    # Only invoke the selected solver after checking the premise and version.
    dependencies=usable ? [prior.receipt.id,request.before] : [request.before]
    for r in request.roles
        append!(dependencies,r.history)
    end
    observed=Ref{Any}(nothing)
    call=read_knowledge!(book,manifest.program,ORDER_PROGRAM,argument;
            purpose=:computation,reader="order_transfer",at=sequence,inputs=(:roles,:prior),output=:hypotheses,
            verify,reads=unique!(dependencies)) do x
        forecast=propose_order_transfer(library,request)
        observed[]=forecast
        return response_digest(forecast)
    end
    frozen=call.status==:read ? observed[] : nothing
    claims=[order_claim(study,r,isnothing(frozen) ? (;expected=nothing) : frozen.proposals[i],
        call.receipt,request.action["id"],request.root,request.before,sequence) for (i,r) in pairs(request.roles)]
    payload=(;request.root,request.before,request.game,request.action,sequence,call,frozen,claims)
    stamp=response_digest(payload)
    ticket=(;seal,stamp)
    get!(study.pending,request.root,ticket)==ticket || error("Changed pending order study")
    return payload
end

function review_order_study!(study,trial,rows,group)
    root=trial.root
    stamp=response_digest(trial)
    length(rows)==length(trial.claims)>0 && all(r->r.root==root && r.action==trial.action &&
        r.game==trial.game && r.before==trial.before && r.event==first(rows).event,rows) ||
        error("Changed payment or role order")
    for (r,c) in zip(rows,trial.claims)
        r.role.site==c.site && r.role.key==c.key || error("Changed binding after dispatch")
    end
    event=first(rows).event
    seal=order_seal((r.role for r in rows))
    paid=response_digest((;event,group,seal,values=[r.value for r in rows]))
    if haskey(study.payments,root)
        p=study.payments[root]
        stamp==p.stamp && paid==p.paid || error("Conflicting role settlement")
        return deepcopy(p.report)
    end
    get(study.pending,root,nothing)==(;seal,stamp) || error("Unregistered role forecast")
    !haskey(study.events,event) && event!=trial.before &&
        all(r->r.value===nothing || r.value in REBINDING_OUTCOMES,rows) ||
        error("Repeated role event or invalid role value")
    # An unconfirmed counterexample stays in the raw results. It cannot
    # invalidate a projection or teach any later role, including a sibling.
    bound=group isa String && !isempty(group) && group==event
    live=!isnothing(trial.frozen) && trial.call.receipt.id ∉ study.book.index.invalid
    observations=bound && live ? rows : [merge(r,(value=nothing,)) for r in rows]
    reviews=isnothing(trial.frozen) ? nothing : review_order_transfer!(study.library,trial.frozen,observations)
    # No sibling update is visible until every role of the command is read.
    results=[(;r.value,fresh=bound && group ∉ c.baseline.groups,
        question=!isnothing(c.question) && c.question.status==:read) for (r,c) in zip(rows,trial.claims)]
    if bound
        for r in rows
            isnothing(r.value) && continue
            remember_order!(study.witnesses,r)
            key=order_local_key(r.role,r.action["id"])
            entry=(;r.event,group,r.value)
            push!(get!(Vector{NamedTuple},study.local_rows,key),entry)
        end
    end
    report=(;root,event,group,reviews,results,confirmation=bound,active_prior=live)
    study.payments[root]=(;stamp,paid,report=deepcopy(report))
    study.events[event]=root
    delete!(study.pending,root)
    return report
end
