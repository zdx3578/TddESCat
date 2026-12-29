# Applications receive only the result of the registered term.  A consumer
# provides input rows and port numbers.  There is no executable callback or
# caller-supplied result on the path that issues a knowledge receipt.
function finite_groups(program,weights,selections)
    groups=NamedTuple[]
    needed=zeros(Int,length(selections))
    for key in sort!(collect(keys(weights)))
        plans=[finite_read_plan(program,collect(Int,key),ports) for ports in selections]
        n=weights[key]
        for (i,plan) in pairs(plans)
            isempty(plan.needed) || (needed[i]=Base.checked_add(needed[i],n))
        end
        push!(groups,(;key,weights=n,plans))
    end
    (;groups,needed)
end

# Each receipt binds its own multiplicities and only the input projection
# needed by that reader.  A closed fibre costs no look at a later value.
# Multiple readers can ask for overlapping ports.  Only term evaluation
# is shared.  Each reader still gets a separate vector and open count.
function finite_reduce(program,groups,selections,counts;audience=eachindex(selections))
    sig=program.sig
    now=findall(iszero,sig.available)
    totals=[zeros(Int,length(ports)) for ports in selections]
    open=zeros(Int,length(selections))
    material=[Vector{Int}[] for _ in selections]
    active=Dict{Tuple,Vector{Tuple{Int,Vector{Int}}}}()
    for g in groups, i in audience
        plan=g.plans[i]
        if plan.status==:constant
            push!(material[i],[0;collect(Int,g.key);g.weights])
            for (j,v) in pairs(plan.constant)
                totals[i][j]=Base.checked_add(totals[i][j],Base.checked_mul(g.weights,v))
            end
        else
            push!(get!(valtype(active),active,g.key),(i,sort!([now;plan.needed])))
        end
    end
    # Where every completion is covered, a port without a separating
    # witness can be filled with any legal value.  A partial fibre keeps
    # every late argument.  This also works for interleaved availability.
    demanded=Dict(prefix=>sort!(unique!(reduce(vcat,[copy(indices) for (_,indices) in readers])))
        for (prefix,readers) in active)
    cache=Dict{Tuple,Union{Nothing,Vector{Int}}}()
    if !isempty(active)
        known=sig.inputs[now]
        for (key,n) in counts
            prefix=Tuple(finite_pattern(program.language,known,[key[j] for j in now]))
            readers=get(active,prefix,nothing)
            isnothing(readers) && continue
            representative=zeros(Int,length(sig.inputs))
            for j in demanded[prefix]
                representative[j]=key[j]
            end
            shape=Tuple(finite_pattern(program.language,sig.inputs,representative))
            output=get!(cache,shape) do
                execute_finite(program,representative)
            end
            for (i,ports) in readers
                projection=finite_pattern(program.language,sig.inputs[ports],[key[j] for j in ports])
                push!(material[i],[1;length(ports);ports;projection;n])
                if isnothing(output)
                    open[i]=Base.checked_add(open[i],n)
                    continue
                end
                for (j,port) in pairs(selections[i])
                    totals[i][j]=Base.checked_add(totals[i][j],Base.checked_mul(n,output[port]))
                end
            end
        end
    end
    bindings=map(material) do rows
        # Coalesce projected rows before sealing.  Splitting a repeated
        # reading by an irrelevant coordinate cannot create new credit.
        weights=Dict{Vector{Int},Int}()
        for row in rows
            key=row[1:end-1]
            weights[key]=Base.checked_add(get(weights,key,0),last(row))
        end
        program_digest(sort!([[key;n] for (key,n) in weights]))
    end
    (;totals,open,bindings,evaluations=length(cache))
end

function finite_calls!(k,definition,scope,at,before,command,requests,counts,reads)
    denied(status)=(;status,uses=NamedTuple[],needed=Int[],evaluations=0)
    status=live_finite(k,definition,scope,at)
    status==:live || return denied(status)
    bank=k.constructions
    cap=bank.capabilities[definition]
    program=cap.program
    before isa String && !isempty(before) && command isa NTuple{3,Int} && !isempty(requests) &&
        all(x->x isa String && !isempty(x),reads) || throw(ArgumentError("Unbound capability call"))
    selections=[finite_ports(program,r.selected) for r in requests]
    readers=[r.reader for r in requests]
    all(r->r isa String && !isempty(r),readers) && allunique(readers) ||
        throw(ArgumentError("Missing or duplicate capability reader"))
    sources=unique([before;cap.support;reads])
    isdisjoint(sources,k.dependencies.invalid) || return denied(:withdrawn)
    if isnothing(counts)
        q=only(requests)
        value=execute_finite(program,q.arguments)
        isnothing(value) && return denied(:uncovered)
        results=[value[only(selections)]]
        bindings=[nothing]
        evaluations=1
        needed=Int[]
    else
        sig=program.sig
        now=findall(iszero,sig.available)
        known=sig.inputs[now]
        weights=Dict{Tuple,Int}()
        for (key,n) in counts
            key isa Tuple && n isa Int && n>0 || throw(ArgumentError("Invalid finite occurrence"))
            finite_arguments(sig,key,sig.inputs)
            prefix=Tuple(finite_pattern(program.language,known,[key[j] for j in now]))
            weights[prefix]=Base.checked_add(get(weights,prefix,0),n)
        end
        (;groups,needed)=finite_groups(program,weights,selections)
        (;totals,open,bindings,evaluations)=finite_reduce(program,groups,selections,counts)
        results=[(;counts=totals[i],missing=open[i]) for i in eachindex(requests)]
    end
    book=KnowledgeAdmissions(k.dependencies)
    book.latest[(:program,cap.support)]=cap.article
    uses=NamedTuple[]
    for (i,r) in pairs(requests)
        query=(;scope,before,command,r.arguments,selected=selections[i])
        isnothing(counts) || (query=merge(query,(;projection=bindings[i])))
        result=read_knowledge!(book,cap.article,program,query;purpose=:computation,reader=r.reader,at,
            inputs=(:finite_arguments,),output=:finite_results,reads=sources,
            verify=q->(;binding=q.scope==scope && q.before==before,evidence=cap.support ∉ k.dependencies.invalid)) do _
            results[i]
        end
        if result.status==:read
            receipt=result.receipt
            row=(;definition,cap.question,receipt)
            get!(bank.capability_uses,receipt.id,row)==row || error("Repeated capability payment changed")
        end
        push!(uses,result)
    end
    (;status=all(use->use.status==:read,uses) ? :read : :partial,uses,needed,evaluations)
end

function apply_finite!(k,definition,scope,reader,at,before,command,arguments,selected)
    batch=finite_calls!(k,definition,scope,at,before,command,[(;reader,arguments,selected)],nothing,String[])
    isempty(batch.uses) ? (;batch.status,value=nothing,receipt=nothing) : only(batch.uses)
end

function apply_finite_counts!(k,definition,scope,at,before,command,requests,counts::AbstractDict;reads=String[])
    finite_calls!(k,definition,scope,at,before,command,requests,counts,reads)
end
