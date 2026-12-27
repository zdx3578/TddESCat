# The command domain is already finite and authorized by the caller. A
# common answer column gets one CAP arrow, even for a large painted object.
function goal_columns(answers)
    m=length(first(answers))
    m>0 && all(a->length(a)==m && all(k->k isa Integer && !(k isa Bool) && -1<=k<=1,a),answers) ||
        throw(ArgumentError("invalid member answers"))
    columns=Vector{Int}[]
    index=Dict{Vector{Int},Int}()
    binding=Int[]
    for j in 1:m
        column=Int[2+a[j] for a in answers]
        i=get!(index,column) do
            push!(columns,column)
            length(columns)
        end
        push!(binding,i)
    end
    # Selectivity changes work order only. The original occurrence binding
    # remains invertible and the partition spans all columns, including
    # those on which every currently admissible action fails.
    order=sortperm(columns;by=v->count(==(3),v))
    columns=columns[order]
    binding=invperm(order)[binding]
    columns,binding
end

function goal_block(access,answers;worker=ACTIVE_QUOTIENT[])
    n=length(answers)
    0<n<=32 && n==length(access) && all(v->v isa Bool,access) ||
        throw(ArgumentError("invalid command domain"))
    columns,binding=goal_columns(answers)
    allowed=Int[1+v for v in access]
    result=nothing
    sent=received=0
    if !isnothing(worker)
        worker isa ActionKernel || error("different preimage worker")
        request=IOBuffer()
        println(request,n)
        println(request,length(columns))
        println(request,join(allowed,' '))
        for c in columns
            println(request,join(c,' '))
        end
        sent=action_payload_bytes("preimage",request)
        fields=action_exchange(worker,request,"preimage")
        received=sizeof("preimage\n")+sum(i->ndigits(i)+1,fields)
        k=length(columns)
        !isempty(fields) && 0<=first(fields)<=n && length(fields)==1+k+n+first(fields) ||
            error("truncated goal preimage")
        result=(;counts=fields[2:1+k],classes=fields[2+k:1+k+n],selected=fields[2+k+n:end])
    end
    active=findall(identity,access)
    counts=Int[]
    for c in columns
        filter!(i->c[i]==3,active)
        push!(counts,length(active))
    end
    classes=feature_classes([(allowed[i],answers[i]) for i in 1:n])
    if !isnothing(result)
        result.counts==counts && result.selected==active && Set(result.classes)==Set(classes) &&
            feature_classes(result.classes)==classes ||
            error("non-commuting goal projection")
    else
        result=(;counts,classes,selected=active)
    end
    (;allowed,columns,binding,result...,sent,received)
end

# The request table may be shared. The binding back to source members
# and the eligibility of individual commands belong to this question.
function resolve_goal_image(worker,access,answers,memo)
    worker isa ActionKernel || throw(ArgumentError("Missing native joint goal solver"))
    columns,binding=goal_columns(answers)
    allowed=Int[1+v for v in access]
    key=Vector{Int}[allowed,columns...]
    n=length(access)
    proof=get!(memo,key) do
        request=IOBuffer()
        println(request,n)
        println(request,-length(columns))
        for row in key
            println(request,join(row,' '))
        end
        raw=action_exchange(worker,request,"preimage")
        length(raw)>=3 || error("Truncated joint verdict")
        a,b,c=raw[1:3]
        0<=a<=n && 0<=b<=n-a && 0<=c<=length(columns) && length(raw)==3+a+b+c ||
            error("Invalid joint verdict shape")
        selected=raw[4:3+a]
        unknown=raw[4+a:3+a+b]
        core=raw[4+a+b:end]
        all(i->1<=i<=n && access[i],Iterators.flatten((selected,unknown))) &&
            allunique(vcat(selected,unknown)) && issorted(selected) && issorted(unknown) &&
            issorted(core) && allunique(core) && all(in(eachindex(columns)),core) &&
            (isempty(core)==(a+b>0 || !any(access))) || error("Unbound joint verdict")
        (;selected,unknown,core)
    end
    # Reconstitute aliases only after the pure calculation. A proof with
    # duplicate columns needs one representative in an irreducible core.
    (;native=true,selected=copy(proof.selected),unknown=copy(proof.unknown),
       core=sort!(Int[findfirst(==(j),binding) for j in proof.core]),binding)
end

"""Pull back the complete goal through legal commands, with independent block verification."""
function goal_fiber(access,answers;block=32,worker=ACTIVE_QUOTIENT[],resolve=nothing)
    block isa Integer && !(block isa Bool) && 1<=block<=32 &&
        !isempty(answers) && length(answers)==length(access) && all(v->v isa Bool,access) &&
        all(v->length(v)==length(first(answers)),answers) || throw(ArgumentError("invalid goal fiber"))
    isnothing(resolve) || return resolve_goal_image(worker,access,answers,resolve)
    block=Int(block)
    pieces=NamedTuple[]
    selected=Int[]
    for i in 1:block:length(answers)
        span=i:min(length(answers),i+block-1)
        step=goal_block(access[span],answers[span];worker)
        append!(selected,[i+j-1 for j in step.selected])
        push!(pieces,step)
    end
    # Equality of entire columns across two blocks must be checked on
    # the original bindings, never on the block-local quotient indices.
    keys=[(access[i],answers[i]) for i in eachindex(answers)]
    (;version=1,native=!isnothing(worker),block,pieces,selected,
        classes=feature_classes(keys))
end
