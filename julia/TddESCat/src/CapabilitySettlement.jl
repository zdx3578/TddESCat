# A finite graph is learned entirely from paid observations. The scheduler
# supplies only the types, the pure basis and the consumers' requested ports.
function portfolio_interface()
    finite_signature([2,16],[2,2,2],[1,1,1],[[1,2,2,1],[2,1,0,1,1,0],[3,1,1,1,0,0,0,1]];
        available=[0,0,1],phase=1)
end
const PORTFOLIO_SCOPE="public/final-frame/point"
const PORTFOLIO_CALLERS=(("relative",(1,2)),("joint",(3,)))

# A post-action collector is the only source of examples. It sees the
# settled set of responding predictors. No formula, name or root number
# crosses the synthesis boundary.
function portfolio_examples(occurrences)
    rows=Vector{Int}[]
    for triple in keys(occurrences)
        colours=triple[1:end-1]
        accepted=findall(==(last(triple)),colours)
        assignment=zeros(Int,length(colours)+1)
        length(accepted)<=1 && (assignment[isempty(accepted) ? lastindex(assignment) : only(accepted)]=1)
        push!(rows,[collect(Int,triple);assignment])
    end
    sort!(rows)
end

function portfolio_counts(plain,near,actual)
    length(plain)==length(near)==length(actual) || error("Different portfolio surfaces")
    counts=Dict{NTuple{3,Int},Int}()
    for i in eachindex(actual)
        key=(plain[i],near[i],actual[i])
        counts[key]=get(counts,key,0)+1
    end
    counts
end

function portfolio_image(frame,edits)
    image=GeneratedReads.raster(frame)
    previous=0
    for (i,value) in edits
        previous<i<=length(image) && value isa Int && 0<=value<16 && image[i]!=value ||
            error("Changed or duplicate forecast cell")
        image[i]=value
        previous=i
    end
    image
end

# One plan for each visible orbit. The two audiences share the executable,
# but constant answers neither inspect nor depend on a later pixel.
function portfolio_plan(program,first,second)
    pairs_seen=Dict{NTuple{2,Int},Int}()
    for i in eachindex(first,second)
        pair=(first[i],second[i])
        pairs_seen[pair]=get(pairs_seen,pair,0)+1
    end
    visible=program.sig.inputs[1:2]
    table=Dict{NTuple{2,Int},Int}()
    for (pair,n) in pairs_seen
        key=Tuple(finite_pattern(program.language,visible,pair))
        table[key]=get(table,key,0)+n
    end
    groups=NamedTuple[]
    needed=zeros(Int,length(PORTFOLIO_CALLERS))
    for key in sort!(collect(keys(table)))
        plans=[finite_read_plan(program,collect(key),collect(s)) for (_,s) in PORTFOLIO_CALLERS]
        weights=table[key]
        for (i,plan) in pairs(plans)
            isempty(plan.needed) || (needed[i]+=weights)
        end
        push!(groups,(;key,weights,plans))
    end
    (;groups,needed)
end

function portfolio_proof(k,at)
    bank=k.constructions
    sig=portfolio_interface()
    request=(;scope=PORTFOLIO_SCOPE,inputs=(;sig.inputs,sig.sizes,sig.operations,sig.available),
        outputs=sig.outputs,phase=sig.phase)
    question=program_digest(request)
    demand=get(bank.demands,question,nothing)
    missing=(;question,definition=nothing,program=nothing,support=nothing,sources=String[],alternatives=Int[])
    isnothing(demand) && return missing
    for definition in Iterators.reverse(demand.definitions)
        live_finite(k,definition,PORTFOLIO_SCOPE,at)==:live || continue
        cap=bank.capabilities[definition]
        sources=String[]
        alternatives=Int[]
        for id in cap.dependencies
            paths=k.dependencies.owners[id].origin.proof_paths
            roots=[p for p in paths if isdisjoint(p,k.dependencies.invalid) && demand.evidence[p[2]].at<at]
            isempty(roots) && error("Detached finite proof")
            append!(sources,first(roots))
            push!(alternatives,length(roots))
        end
        return (;question,definition,cap.program,cap.support,sources=sort!(unique!(sources)),alternatives)
    end
    missing
end

function portfolio_balance(k,reads)
    balance=0
    for id in reads
        prior=get(k.constructions.capability_history,id,nothing)
        isnothing(prior) && continue
        prior.delta==0 && continue
        prior.paid in k.dependencies.invalid && continue
        balance+=prior.delta
    end
    balance
end

function freeze_portfolio(k,frame,before,action,at,forecasts,reads)
    command=action_key(action)
    base=GeneratedReads.raster(frame)
    first,second=forecasts.plain,forecasts.last
    length(first)==length(second)==length(base) && !isempty(base) &&
        all(c->0<=c<16,first) && all(c->0<=c<16,second) &&
        allunique(reads) && last(reads)==before && isdisjoint(reads,k.dependencies.invalid) ||
            error("Unbound portfolio inputs")
    proof=portfolio_proof(k,at)
    plan=isnothing(proof.program) ? (;groups=NamedTuple[],needed=[0,0]) :
        portfolio_plan(proof.program,first,second)
    edits=[[(i,r[i]) for i in eachindex(r) if r[i]!=base[i]] for r in (first,second)]
    balance=portfolio_balance(k,reads)
    selected=isnothing(proof.program) ? nothing : balance>0 ? 1 : 2
    body=(;before,command,at,proof,reads,edits,balance,selected,plan)
    (;body...,seal=program_digest(body))
end

function portfolio_dispatch(plan,before,command)
    program_field(plan,:before)==before && program_command(plan)==command || error("Wrong portfolio binding")
    proof=program_field(plan,:proof)
    definition=program_field(proof,:definition)
    program=program_field(proof,:program)
    seal=program_field(plan,:seal)
    body=Dict(String(key)=>program_field(plan,Symbol(key)) for key in keys(plan) if String(key)!="seal")
    seal==program_digest(body) || error("Changed portfolio inputs")
    isnothing(definition)==isnothing(program) || error("Missing finite definition")
    isnothing(definition) && return ()
    question=program_field(proof,:question)
    definition==program_digest((question,program)) || error("Substituted finite definition")
    Tuple((;reader,role="settlement",question,definition,material=(seal,ports),slot)
        for (slot,(reader,ports)) in pairs(PORTFOLIO_CALLERS))
end

# Execute once per actually encountered shape. In particular no argument
# representing a future result is passed to a constant consumer.
function portfolio_values(program,plans,counts;audience=eachindex(PORTFOLIO_CALLERS))
    totals=zeros(Int,length(program.roots))
    open=zeros(Int,length(PORTFOLIO_CALLERS))
    demand=Dict{NTuple{2,Int},Vector{Int}}()
    # A closed fibre is paid entirely from the pre-dispatch multiplicity.
    # In particular a comparison with no disagreement can run before
    # the receipt is exposed to either the audit or the training collector.
    for g in plans, i in audience
        rule=g.plans[i]
        if isempty(rule.needed)
            for (port,value) in zip(PORTFOLIO_CALLERS[i][2],rule.constant)
                totals[port]+=g.weights*value
            end
        else
            push!(get!(Vector{Int},demand,g.key),i)
        end
    end
    isempty(demand) && return (;totals,open,evaluations=0)
    cache=Dict{NTuple{3,Int},Union{Nothing,Vector{Int}}}()
    for (key,n) in counts
        shape=Tuple(finite_pattern(program.language,program.sig.inputs,key))
        readers=get(demand,shape[1:2],nothing)
        isnothing(readers) && continue
        result=get!(cache,shape) do
            execute_finite(program,key)
        end
        for i in readers
            if isnothing(result)
                open[i]+=n
                continue
            end
            for port in PORTFOLIO_CALLERS[i][2]
                totals[port]+=n*result[port]
            end
        end
    end
    (;totals,open,evaluations=length(cache))
end

portfolio_application(c,before,cmd)=semantic_hash([c.question,c.definition,program_digest([before,cmd,c.material]),c.reader,c.role])

function settle_portfolio!(k,before,after,event,plan)
    ref=event["event_id"]
    sequence=event["sequence"]
    cmd=action_key(event["action"])
    ref!=event["before_ref"] && ref ∉ plan.reads && plan.at==sequence && after.action==event["action"] ||
        error("Unbound portfolio receipt")
    callers=portfolio_dispatch(plan,event["before_ref"],cmd)
    root=scoped_event_root(event)
    image=program_digest([(size(f),GeneratedReads.screen(f)) for f in after.frames])
    receipt=program_digest((root,plan.seal,before.guid,after.guid,after.state,after.levels_completed,after.full_reset,
        size(last(before.frames)),GeneratedReads.screen(last(before.frames)),
        image))
    bank=k.constructions
    prior=get(bank.capability_history,ref,nothing)
    if !isnothing(prior)
        prior.receipt==receipt || error("Changed portfolio payment")
        return prior.result
    end
    all(row->row.sequence<sequence,values(bank.capability_history)) || error("Out-of-order portfolio settlement")
    frame=last(before.frames)
    a,b=portfolio_image.(Ref(frame),plan.edits)
    proof=plan.proof
    definition=proof.definition
    boundary=receipt_query_boundary(before,after).history
    allowed=isdisjoint([ref;plan.reads;proof.sources],k.dependencies.invalid)
    outcome=boundary!=:continuous ? "boundary" : !allowed ? "withdrawn" :
        isnothing(definition) ? "learning" : "settled"
    if allowed
        forecast=freeze_portfolio(k,frame,plan.before,event["action"],sequence,(plain=a,last=b),plan.reads)
        plan.seal==forecast.seal || error("Portfolio changed between dispatch and receipt")
    end
    uses=NamedTuple[]
    delta=0
    revision=nothing
    values_paid=nothing
    errors=nothing
    paid=nothing
    if outcome in ("learning","settled")
        actual=GeneratedReads.raster(last(after.frames))
        counts=portfolio_counts(a,b,actual)
        # Consumer and audit never share an output column. The raw receipt
        # is collected for the next request after today's payments close.
        if !isnothing(definition)
            scores=portfolio_values(proof.program,plan.plan.groups,counts)
            for (slot,(reader,ports)) in pairs(PORTFOLIO_CALLERS)
                arguments=(;root,plan.seal,needed=plan.plan.needed[slot])
                use=call_finite!(k,definition,PORTFOLIO_SCOPE,reader,sequence,plan.before,cmd,
                        arguments,collect(ports);reads=[ref;plan.reads]) do query
                    (;counts=scores.totals[query.selected],missing=scores.open[slot])
                end
                use.status==:read || error("Lost finite capability grant")
                status=use.value.missing==0 ? "supported" : "unreadable"
                push!(uses,(;reader,status,id=portfolio_application(callers[slot],plan.before,cmd),answer=use.value))
                if slot==1 && status=="supported"
                    delta=use.value.counts[1]-use.value.counts[2]
                    paid=use.receipt.id
                end
            end
            any(>(0),scores.open) && (outcome="partial")
            values_paid=scores
        end
        costs=[count(i->v[i]!=actual[i],eachindex(actual)) for v in (a,b)]
        errors=[costs;isnothing(plan.selected) ? nothing : costs[plan.selected]]
        rows=portfolio_examples(counts)
        source=(;at=sequence,before=plan.before,event=ref,rows)
        next=register_output_construction!(k,portfolio_interface(),PORTFOLIO_SCOPE,[source])
        revision=(;status=String(next.status),definition=get(next,:definition,nothing),
            shapes=length(rows),positions=length(actual))
        typed_requirement!(k,PORTFOLIO_SCOPE,(:known_frames,:closed_comparisons),(:frame,),0).evidence[ref]=
            (;at=sequence,plan.before,event=ref,paid)
    else
        for c in callers
            push!(uses,(;c.reader,status="unreadable",id=portfolio_application(c,plan.before,cmd),answer=nothing))
        end
    end
    result=(;event=ref,plan.before,plan.seal,image,status=outcome,definition,uses,values=values_paid,errors,delta,revision)
    bank.capability_history[ref]=(;sequence,receipt,paid,delta,result)
    result
end
