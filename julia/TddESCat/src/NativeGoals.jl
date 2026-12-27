# The command domain is already finite and authorized by the caller. A
# common answer column gets one CAP arrow, even for a large painted object.
function goal_block(access,answers;worker=CHANNEL[])
    n=length(answers)
    0<n<=32 && n==length(access) && all(v->v isa Bool,access) ||
        throw(ArgumentError("invalid command domain"))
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
    allowed=Int[1+v for v in access]
    result=nothing
    sent=received=0
    if !isnothing(worker)
        CHANNEL[]===worker || error("different preimage worker")
        request=IOBuffer()
        println(request,n)
        println(request,length(columns))
        println(request,join(allowed,' '))
        for c in columns
            println(request,join(c,' '))
        end
        sent=AdjacentEffects.action_payload_bytes("preimage",request)
        fields=exchange(worker,request,"preimage")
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
    classes=AdjacentEffects.feature_classes([(allowed[i],answers[i]) for i in 1:n])
    if !isnothing(result)
        result.counts==counts && result.selected==active && Set(result.classes)==Set(classes) &&
            AdjacentEffects.feature_classes(result.classes)==classes ||
            error("non-commuting goal projection")
    else
        result=(;counts,classes,selected=active)
    end
    (;allowed,columns,binding,result...,sent,received)
end

"""Pull back the complete goal through legal commands, with independent block verification."""
function goal_fiber(access,answers;block=32)
    block isa Integer && !(block isa Bool) && 1<=block<=32 &&
        !isempty(answers) && length(answers)==length(access) &&
        all(v->length(v)==length(first(answers)),answers) || throw(ArgumentError("invalid goal fiber"))
    block=Int(block)
    pieces=NamedTuple[]
    selected=Int[]
    for i in 1:block:length(answers)
        span=i:min(length(answers),i+block-1)
        step=goal_block(access[span],answers[span])
        append!(selected,[i+j-1 for j in step.selected])
        push!(pieces,step)
    end
    # Equality of entire columns across two blocks must be checked on
    # the original bindings, never on the block-local quotient indices.
    keys=[(access[i],answers[i]) for i in eachindex(answers)]
    (;version=1,native=!isnothing(CHANNEL[]),block,pieces,selected,
        classes=AdjacentEffects.feature_classes(keys))
end
