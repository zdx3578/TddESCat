# Public, finite pure maps only. The first sort is Bool. Other sorts have
# independent identities even when they happen to have equal cardinality.
# A requirement records when each argument becomes available. The kernel
# sees only its typed graph and completed rows, never a use or source name.
function finite_signature(sizes,inputs,outputs,operations;available=zeros(Int,length(inputs)),phase=0)
    ints(xs)=all(x->x isa Int,xs)
    ints(sizes) && !isempty(sizes) && first(sizes)==2 && minimum(sizes)>0 &&
        ints(inputs) && !isempty(inputs) && ints(outputs) && !isempty(outputs) &&
        all(in(eachindex(sizes)),inputs) && all(in(eachindex(sizes)),outputs) &&
        phase isa Int && phase in 0:1 && length(available)==length(inputs) && ints(available) &&
        all(in(0:phase),available) || throw(ArgumentError("Invalid typed capability interface"))
    for op in operations
        length(op)>=4 && ints(op) || throw(ArgumentError("Malformed finite operation"))
        kind,x,y,z=op
        x in eachindex(sizes) && z in eachindex(sizes) || throw(ArgumentError("Undeclared finite sort"))
        count=if kind==1 && x==y && z==1
            0
        elseif kind==2 && y==0
            sizes[x]
        elseif kind==3 && y in eachindex(sizes)
            Base.checked_mul(sizes[x],sizes[y])
        else
            throw(ArgumentError("Incompatible finite operation"))
        end
        length(op)-4==count && all(v->0<=v<sizes[z],Iterators.drop(op,4)) ||
            throw(ArgumentError("Operation is not total on its declared domain"))
    end
    (;sizes=collect(Int,sizes),inputs=collect(Int,inputs),outputs=collect(Int,outputs),
        operations=Vector{Int}[collect(Int,op) for op in operations],available=collect(Int,available),phase)
end

include("ImageDefinitions.jl")

function finite_arguments(sig,arguments,sorts)
    length(arguments)==length(sorts) && all(i->arguments[i] isa Int &&
        0<=arguments[i]<sig.sizes[sorts[i]],eachindex(sorts)) || throw(ArgumentError("Ill-typed finite input"))
    nothing
end

function finite_languages(sig)
    required=Set(sig.outputs)
    while true
        prior=length(required)
        for op in sig.operations
            op[4] in required || continue
            push!(required,op[2])
            op[3]>0 && push!(required,op[3])
        end
        length(required)==prior && break
    end
    nominal=setdiff(2:length(sig.sizes),sig.outputs)
    for op in sig.operations
        op[1]!=1 && op[4] in required && setdiff!(nominal,op[2:4])
    end
    (;nominal,required=sort!(collect(required)))
end

# The first occurrence of each atom gives its local name. Retain the
# nominal transport when restricting to only the known arguments.
function finite_pattern(language,sorts,arguments)
    key=Int[]
    for (i,s) in enumerate(sorts)
        if s ∉ language.required
            push!(key,0)
        elseif s in language.nominal
            representative=-1
            last=-1
            for k in 1:i-1
                sorts[k]==s || continue
                last=max(last,key[k])
                if arguments[k]==arguments[i]
                    representative=key[k]
                    break
                end
            end
            push!(key,representative<0 ? last+1 : representative)
        else
            push!(key,arguments[i])
        end
    end
    key
end

function finite_expression(sig,nodes,arguments)
    values=Vector{Int}(undef,length(nodes))
    for (i,(op,a,b,_)) in pairs(nodes)
        if op==0
            values[i]=arguments[a]
        else
            row=sig.operations[op]
            values[i]=row[1]==1 ? Int(values[a]==values[b]) : row[1]==2 ?
                row[5+values[a]] : row[5+values[a]*sig.sizes[row[3]]+values[b]]
        end
    end
    values
end

function check_finite_node(sig,nodes,i,op,a,b,t)
    if op==0
        a in eachindex(sig.inputs) && b==0 && t==sig.inputs[a] || error("Unbound finite argument")
        return
    end
    op in eachindex(sig.operations) || error("Undeclared finite operation")
    row=sig.operations[op]
    0<a<i && nodes[a][4]==row[2] && (row[3]==0 ? b==0 : 0<b<i && nodes[b][4]==row[3]) &&
        t==row[4] || error("Cyclic or mistyped finite expression")
end

# Keep canonical syntax in the executable. Alternative derivations remain
# separately recoverable, even when diagnostic traces are disabled.
function finite_slice(nodes,roots)
    used=Set(roots)
    for i in reverse(eachindex(nodes))
        i in used || continue
        op,a,b,_=nodes[i]
        op==0 && continue
        push!(used,a)
        b!=0 && push!(used,b)
    end
    order=sort!(collect(used))
    renumber=Dict(k=>i for (i,k) in pairs(order))
    renumber[0]=0
    code=NTuple{4,Int}[]
    for i in order
        op,a,b,t=nodes[i]
        push!(code,op==0 ? nodes[i] : (op,renumber[a],renumber[b],t))
    end
    (;code,roots=[renumber[k] for k in roots])
end

# GAP owns at most one frontier in each of the slots of ACFiniteTerms.
# A token names a consumable native object. It is never the durable identity
# of a search. An exact prefix can be rebuilt after a fork, eviction or restart.
const FINITE_HOT_SLOTS=16
finite_slot(token)=mod1(token,FINITE_HOT_SLOTS)
finite_counts(x)=(x.total,x.covered,x.examined,x.routes,x.visited,x.attempts)
finite_stamp(c)=response_digest((c.session,c.key,c.token,finite_counts(c)))

function finite_page!(worker,sig,rows,key,work,cursor)
    function request(token,budget)
        budget>0 || error("Invalid finite page budget")
        message=IOBuffer()
        println(message,length(rows))
        println(message,join((length(sig.sizes),length(sig.inputs),length(sig.outputs),length(sig.operations),token,budget),' '))
        for values in (sig.sizes,sig.inputs,sig.outputs)
            println(message,join(values,' '))
        end
        for op in sig.operations
            println(message,length(op))
            println(message,join(op,' '))
        end
        for row in rows
            println(message,join(row,' '))
        end
        raw=NativeActionCategory.exchange(worker,message,"finite_terms")
        length(raw)>=8 && raw[1]==1 || error("Missing finite synthesis envelope")
        # Issuing a new handle replaces a slot even if later checks reject
        # this response. A sibling must not forward the evicted token.
        raw[2]>0 && delete!(worker.finite_leases,finite_slot(raw[2]))
        raw
    end

    lock(worker.kernel.guard) do
        session=worker.kernel.session
        leases=worker.finite_leases
        token=prior=0
        if !isnothing(cursor)
            cursor.status==:pending && cursor.key==key && cursor.token isa Int && cursor.token>0 &&
                hasproperty(cursor,:stamp) && all(n->n isa Int && n>=0,finite_counts(cursor)) &&
                cursor.total>=max(1,cursor.covered) && cursor.examined>=cursor.visited &&
                cursor.stamp==finite_stamp(cursor) ||
                error("Changed finite frontier")
            prior=Base.Checked.checked_add(cursor.total,cursor.visited)
            slot=finite_slot(cursor.token)
            if cursor.session==session && get(leases,slot,nothing)==cursor.stamp
                token=cursor.token
                delete!(leases,slot)
            else
                # A domain representative and an expanded node each cost one
                # unit. Replaying them is a distinct, metered native exchange.
                page=request(0,prior)
                length(page)==8 && page[2]>0 && Tuple(page[3:8])==finite_counts(cursor) ||
                    error("Could not reproduce the frozen finite frontier")
                token=page[2]
            end
        end
        raw=request(token,work)
        _,token,total,covered,examined,routes,visited,attempts=raw
        total>0 && 0<=covered<=total && 0<=visited<=examined && routes>=0 && attempts>=0 ||
            error("Inconsistent finite counts")
        if token>0
            length(raw)==8 && (covered==0 || visited<examined) &&
                Base.Checked.checked_add(total,visited)==Base.Checked.checked_add(prior,work) ||
                error("Inconsistent finite progress")
            c=(;status=:pending,token,session,key,total,covered,examined,routes,visited,attempts)
            stamp=finite_stamp(c)
            leases[finite_slot(token)]=stamp
            return (;c...,stamp)
        end
        raw
    end
end

function finite_synthesis(sig,rows;work=128,cursor=nothing)
    !isempty(rows) && work isa Int && work>0 || throw(ArgumentError("Missing finite examples or work"))
    sig==finite_signature(sig.sizes,sig.inputs,sig.outputs,sig.operations;sig.available,sig.phase) ||
        throw(ArgumentError("Changed finite signature"))
    width=[sig.inputs;sig.outputs]
    foreach(r->finite_arguments(sig,r,width),rows)
    worker=NativeActionCategory.CHANNEL[]
    isnothing(worker) && error("Finite synthesis requires the live CAP process")
    raw=finite_page!(worker,sig,rows,response_digest((sig,rows)),work,cursor)
    raw isa NamedTuple && return raw
    _,token,total,covered,examined,routes,visited,attempts=raw
    p=length(sig.inputs)
    token==0 && covered>0 && examined==visited &&
        length(raw)==8+length(rows)+total*p+4*(examined+routes+length(sig.outputs)) ||
        error("Truncated finite proof")
    offset=8
    take(n)=begin
        base=offset
        offset+=n
        raw[base+1:offset]
    end
    projection=take(length(rows))
    domain=[take(p) for _ in 1:total]
    nodes=NTuple{4,Int}[Tuple(take(4)) for _ in 1:examined]
    derivations=NTuple{4,Int}[Tuple(take(4)) for _ in 1:routes]
    matches=NTuple{4,Int}[Tuple(take(4)) for _ in sig.outputs]
    language=finite_languages(sig)
    issorted(domain) && allunique(domain) && length(unique(projection))==covered || error("Invalid finite image")
    for r in domain
        finite_arguments(sig,r,sig.inputs)
        finite_pattern(language,sig.inputs,r)==r || error("Noncanonical finite domain")
    end
    for (i,row) in pairs(rows)
        1<=projection[i]<=total && domain[projection[i]]==finite_pattern(language,sig.inputs,row) ||
            error("Projection changed its source")
    end
    for (i,node) in pairs(nodes)
        check_finite_node(sig,nodes,i,node...)
    end
    for (k,op,a,b) in derivations
        k in eachindex(nodes) || error("Unbound alternative definition")
        check_finite_node(sig,nodes,examined+1,op,a,b,nodes[k][4])
    end
    rawvalues=[finite_expression(sig,nodes,r) for r in domain]
    for (idx,values) in pairs(rawvalues), (k,op,a,b) in derivations
        if op==0
            values[k]==domain[idx][a] || error("Invalid projection alias")
            continue
        end
        rule=sig.operations[op]
        v=rule[1]==1 ? Int(values[a]==values[b]) : rule[1]==2 ? rule[5+values[a]] :
            rule[5+values[a]*sig.sizes[rule[3]]+values[b]]
        v==values[k] || error("Non-equivalent finite derivation")
    end
    roots=Int[]
    for (j,(root,count,u,v)) in pairs(matches)
        if u!=0 || v!=0
            1<=u<v<=length(rows) && root==count==0 && projection[u]==projection[v] &&
                rows[u][p+j]!=rows[v][p+j] || error("False finite counterexample")
            return (;status=:conflict,witness=(u,v),port=j,projection,examined,attempts,covered)
        end
        candidates=[i for i in eachindex(nodes) if nodes[i][4]==sig.outputs[j] &&
            all(k->rawvalues[projection[k]][i]==rows[k][p+j],eachindex(rows))]
        length(candidates)==count && root==(count==0 ? 0 : first(candidates)) || error("Changed native factor")
        count==0 && return (;status=:unexpressed,port=j,projection,examined,attempts,covered)
        push!(roots,root)
    end
    slice=finite_slice(nodes,roots)
    observed=sort!(unique(projection))
    # Input vectors belong to the proposer. Published code must survive
    # the proposer reusing its operation tables for a different question.
    program=(;sig=deepcopy(sig),language,domain,observed,slice.code,slice.roots)
    all(r->execute_finite(program,r[1:p])==r[p+1:end],rows) || error("Finite program failed original observations")
    status=covered==total ? :complete : :partial
    (;status,program,nodes,derivations,matches,projection,covered,examined,attempts)
end

function execute_finite(program,arguments)
    sig=program.sig
    finite_arguments(sig,arguments,sig.inputs)
    shape=finite_pattern(program.language,sig.inputs,arguments)
    index=searchsortedfirst(program.domain,shape)
    index in program.observed && program.domain[index]==shape || return nothing
    finite_expression(sig,program.code,arguments)[program.roots]
end

function finite_ports(program,ports)
    ports isa Union{Tuple,AbstractVector} && !isempty(ports) && allunique(ports) &&
        all(i->i isa Int && i in eachindex(program.roots),ports) ||
        throw(ArgumentError("Unbound output request"))
    collect(Int,ports)
end

# Compare only completions consistent with the prefix. For a missing fibre
# retain the read and an explicit open result, never the first fitting answer.
function finite_read_plan(program,known,selected)
    sig=program.sig
    visible=findall(==(0),sig.available)
    late=findall(==(1),sig.available)
    finite_arguments(sig,known,sig.inputs[visible])
    selected=finite_ports(program,selected)
    pattern=finite_pattern(program.language,sig.inputs[visible],known)
    rows=Int[]
    answers=Vector{Int}[]
    for (i,row) in pairs(program.domain)
        finite_pattern(program.language,sig.inputs[visible],row[visible])==pattern || continue
        i in program.observed || return (;status=:partial,needed=late,constant=nothing,witnesses=NTuple{3,Int}[])
        push!(rows,i)
        push!(answers,finite_expression(sig,program.code,row)[program.roots[selected]])
    end
    isempty(rows) && error("Missing legal completion")
    all(==(first(answers)),answers) && return (;status=:constant,needed=Int[],constant=first(answers),witnesses=NTuple{3,Int}[])
    witnesses=NTuple{3,Int}[]
    for port in late
        keep=setdiff(eachindex(sig.inputs),[port])
        seen=Dict{Vector{Int},Int}()
        for (k,i) in pairs(rows)
            key=finite_pattern(program.language,sig.inputs[keep],program.domain[i][keep])
            j=get!(seen,key,k)
            if answers[j]!=answers[k]
                push!(witnesses,(port,rows[j],i))
                break
            end
        end
    end
    isempty(witnesses) && error("Nonconstant output without an essential argument")
    (;status=:read,needed=first.(witnesses),constant=nothing,witnesses)
end

# The task identifier depends on the requested interface and domain.
# Every support packet keeps original, ordered occurrences. A correction
# must have its own identity, it cannot edit an old receipt in place.
function typed_requirement!(knowledge,scope,inputs,outputs,phase;key=nothing)
    !isempty(scope) && !isempty(outputs) && phase in (0,1) || throw(ArgumentError("Empty construction requirement"))
    body=(;scope,inputs,outputs,phase)
    question=isnothing(key) ? program_digest(body) : key
    demands=knowledge.constructions.demands
    request=get!(demands,question) do
        (;question,body,status=:observed,evidence=Dict{String,NamedTuple}(),definitions=String[])
    end
    request.body==body || error("Changed construction requirement")
    request
end

# These seals are internal to the knowledge graph. The immutable call id
# and the external proof of a payment continue to use their original inputs.
finite_receipt_stamp(r)=content_hash(JSON.json(Vector{UInt8},(r.at,r.before,r.event,r.rows)))

function checked_finite_receipt(event,r)
    !isnothing(r) && r.event==event && get(r,:stamp,nothing)==finite_receipt_stamp(r) ||
        error("Changed finite observation")
    r
end

function register_finite_requirement!(knowledge,sig,scope,sources)
    !isempty(sources) || throw(ArgumentError("No observed demand"))
    domain=[sig.inputs;sig.outputs]
    batch=Dict{String,NamedTuple}()
    for source in sources
        (;at,before,event,rows)=source
        at isa Int && at>=0 && before isa String && event isa String && !isempty(before) && !isempty(event) &&
            before!=event && !isempty(rows) || throw(ArgumentError("Unbound finite evidence"))
        foreach(r->finite_arguments(sig,r,domain),rows)
        evidence=(;at,before,event,rows=sort!(unique([collect(Int,r) for r in rows])))
        evidence=(;evidence...,stamp=finite_receipt_stamp(evidence))
        get!(batch,event,evidence)==evidence || error("Rewritten finite receipt")
    end
    # Reject a rewritten receipt before changing any of the stored evidence.
    request=typed_requirement!(knowledge,deepcopy(scope),deepcopy((;sig.inputs,sig.sizes,sig.operations,sig.available)),
        copy(sig.outputs),sig.phase)
    for (event,evidence) in batch
        get(request.evidence,event,evidence)==evidence || error("Rewritten finite receipt")
    end
    merge!(request.evidence,batch)
    request
end

# No reader or proof token is part of a reusable definition. A projection
# from raw samples to each supported shape has alternative proofs for that
# shape. All required shapes are conjunctive, so no product of proofs is
# ever materialized.
function finite_path_stamp(request,definition,k,paths)
    stamps=String[]
    for path in paths
        length(path)==2 || error("Invalid finite proof arity")
        before,event=path
        r=get(request.evidence,event,nothing)
        !isnothing(r) && r.event==event && r.before==before && haskey(r,:stamp) ||
            error("Detached finite proof")
        push!(stamps,r.stamp)
    end
    content_hash(JSON.json(Vector{UInt8},(definition,k,stamps)))
end

function finite_proofs!(knowledge,request,definition,program,witnesses)
    index=knowledge.dependencies
    dependencies=String[]
    for k in program.observed
        id="capability-shape/"*definition*"/"*string(k)
        paths=get(witnesses,program.domain[k],nothing)
        isnothing(paths) && throw(ArgumentError("No live root for a required fibre"))
        sort!(paths)
        stamp=finite_path_stamp(request,definition,k,paths)
        register_consumer!(index,id,(;kind=:finite_shape,definition,shape=k,proof_paths=paths,stamp))
        id ∉ index.invalid || throw(ArgumentError("Withdrawn finite proof"))
        push!(dependencies,id)
    end
    dependencies
end

function construct_finite!(knowledge,sig,scope,sources;work=128)
    work isa Int && work>0 || throw(ArgumentError("Missing finite work"))
    request=register_finite_requirement!(knowledge,sig,scope,sources)
    index=knowledge.dependencies
    live=sort!([checked_finite_receipt(event,r) for (event,r) in request.evidence
        if r.before ∉ index.invalid && event ∉ index.invalid];
        by=r->(r.at,r.event))
    isempty(live) && return (;status=:withdrawn)
    bank=knowledge.constructions
    # First collapse duplicates under the declared signature. A conflict
    # keeps both raw rows and the two original occurrence references.
    language=finite_languages(sig)
    keys=Dict{Vector{Int},Int}()
    rows=Vector{Int}[]
    references=String[]
    disputed=BitSet()
    p=length(sig.inputs)
    # A source is unique by event. Bind it once per input fibre while
    # collecting representatives. Different names for the same atom can
    # share an evaluation, but never erase a conflicting answer or proof.
    witnesses=Dict{Vector{Int},Vector{Vector{String}}}()
    for source in live
        inputs=String[source.before,source.event]
        for row in source.rows
            shape=finite_pattern(language,sig.inputs,row)
            paths=get!(Vector{Vector{String}},witnesses,shape)
            (isempty(paths) || last(paths)!==inputs) && push!(paths,inputs)
            k=get!(keys,shape,length(rows)+1)
            if k<=length(rows)
                @views(rows[k][p+1:end]==row[p+1:end]) && continue
                push!(disputed,k)
            end
            push!(rows,row)
            push!(references,source.event)
        end
    end
    # Two different paid answers on a single input fibre refute *every*
    # deterministic release covering that fibre. A synthesis page can end
    # before its first term. Revoke callers now, even if the new search is
    # interrupted. An unanswered fibre never refutes a partial release.
    invalidated=String[]
    if !isempty(disputed)
        affected=String[]
        for id in request.definitions
            old=get(bank.capabilities,id,nothing)
            isnothing(old) && continue
            old.support in index.invalid && continue
            old.article.body.definition==response_digest(old.program) || error("Changed finite program during withdrawal")
            if any(i->!isnothing(execute_finite(old.program,rows[i][1:p])),disputed)
                push!(affected,old.support)
            end
        end
        isempty(affected) || (invalidated=invalidate_dependents!(index,affected))
    end
    # Rebinding a new witness must not run the synthesizer a second time.
    for id in Iterators.reverse(request.definitions)
        prior=get(bank.capabilities,id,nothing)
        isnothing(prior) && continue
        (prior.support in index.invalid || prior.article.id in index.invalid) && continue
        prior.article.body.definition==response_digest(prior.program) || error("Changed finite program during reuse")
        all(r->execute_finite(prior.program,r[1:p])==r[p+1:end],rows) || continue
        finite_proofs!(knowledge,request,id,prior.program,witnesses)
        return (;status=:reused,definition=id,question=request.question)
    end
    # An older checkpoint with only a process-local token is restarted
    # from its receipts. Never forward that token to a different CAP worker.
    prior=get(request,:pending,nothing)
    cursor=!isnothing(prior) && hasproperty(prior,:stamp) &&
        prior.key==response_digest((sig,rows)) ? prior : nothing
    result=finite_synthesis(sig,rows;work,cursor)
    if result.status==:pending
        bank.demands[request.question]=merge(request,(;status=:pending,pending=result))
        return isempty(invalidated) ? result : (;result...,removed=invalidated)
    end
    if result.status in (:conflict,:unexpressed)
        witness=result.status==:conflict ? references[collect(result.witness)] : String[]
        bank.demands[request.question]=merge(request,(;result.status,pending=nothing,witness))
        return (;result...,sources=witness,removed=invalidated,obstacle=finite_obstacle(result.status))
    end
    program=result.program
    definition=program_digest((request.question,program))
    dependencies=finite_proofs!(knowledge,request,definition,program,witnesses)
    at=maximum(r.at for r in live)
    # A rebuilt proof may implement the same function. Give the release
    # a new identity so no past permission or paid call can revive.
    support="capability-proof/"*program_digest((definition,[r.event for r in live]))
    # Scope and member proofs are separable from pure program knowledge.
    register_consumer!(index,support,(;kind=:finite_program,definition,request.question);reads=dependencies)
    support ∉ index.invalid || throw(ArgumentError("Invalidated program proof"))
    article=knowledge_source(:program,support,1,at,program;premises=(:binding,:evidence),
        inputs=(:finite_arguments,),output=:finite_results)
    install_knowledge!(KnowledgeAdmissions(index),article)
    bank.capabilities[definition]=(;request.question,program,support,article,dependencies,
        result.nodes,result.derivations,result.matches,result.projection,references)
    definition in request.definitions || push!(request.definitions,definition)
    bank.demands[request.question]=merge(request,(;result.status,pending=nothing))
    (;result.status,definition,request.question)
end

# A correct value alone is not authority to issue another call. A missing
# reverse posting would make a future withdrawal skip a live consumer.
function check_finite_edges(index,id,refs)
    owner=index.owners[id]
    inputs=sort!(unique!(String[ref for ref in refs]))
    owner.reads==inputs && isempty(owner.watches) && isempty(owner.proofs) &&
        all(ref->haskey(index.readers,ref) && id in index.readers[ref],inputs) ||
        error("Detached finite dependency")
    owner.origin
end

function live_finite(k,definition,scope,at)
    cap=get(k.constructions.capabilities,definition,nothing)
    isnothing(cap) && return :missing
    req=k.constructions.demands[cap.question]
    req.body.scope==scope || return :wrong_use
    cap.article.body.acquired<at || return :future_source
    index=k.dependencies
    any(id->id in index.invalid || !haskey(index.owners,id),(cap.support,cap.article.id)) && return :withdrawn
    installed=index.owners[cap.article.id].origin
    installed.kind==:knowledge_source && installed.article===cap.article &&
        cap.article.body.locator==cap.support && cap.article.id=="knowledge-source/"*response_digest(cap.article.body) ||
        error("Changed finite declaration")
    authorization=check_finite_edges(index,cap.support,cap.dependencies)
    authorization==(;kind=:finite_program,definition,cap.question) || error("Changed finite release")
    cap.article.body.definition==response_digest(cap.program) &&
        program_digest((cap.question,cap.program))==definition &&
        program_digest(req.body)==req.question==cap.question || error("Changed finite definition")
    # Validate the entire conjunction and the binding of each alternative.
    # Evidence is checked once per selected event, including after restore.
    # A later alternative never licenses a call made before its observation.
    observed=cap.program.observed
    length(cap.dependencies)==length(observed) || error("Incomplete finite proof")
    checked=Set{String}()
    for (id,shape) in zip(cap.dependencies,observed)
        id=="capability-shape/"*definition*"/"*string(shape) || error("Changed finite dependency")
        (id in index.invalid || !haskey(index.owners,id)) && return :withdrawn
        origin=index.owners[id].origin
        origin.kind==:finite_shape && origin.definition==definition && origin.shape==shape && isempty(origin.required_reads) ||
            error("Wrong finite proof owner")
        paths=origin.proof_paths
        check_finite_edges(index,id,Iterators.flatten(paths))
        get(origin,:stamp,nothing)==finite_path_stamp(req,definition,shape,paths) ||
            error("Changed finite proof alternatives")
        any(paths) do path
            isdisjoint(path,index.invalid) || return false
            event=last(path)
            source=req.evidence[event]
            if event ∉ checked
                checked_finite_receipt(event,source)
                push!(checked,event)
            end
            source.at<at
        end || return :future_source
    end
    :live
end
