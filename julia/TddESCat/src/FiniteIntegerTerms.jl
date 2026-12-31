# Scalar slots remain free until the typed operator word exists. Each
# assignment belongs to exactly one face of a finite parameter cube.
# All three primitive maps are monotone in their nonnegative input.
# Quotient reverses the order of its strictly positive second operand.
function application(x,word,parameters)
    value=Int128(x)
    for (op,a) in zip(word,parameters)
        if op==1
            value+=a
        elseif op==2
            value=Base.checked_mul(value,Int128(a))
        elseif op==3
            value=div(value,a)
        else
            throw(ArgumentError("Unknown integer operator"))
        end
    end
    value
end

function assignments!(emit,work,word,lo,hi,source,target)
    charge!(work)
    lower=ntuple(i->word[i]==3 ? hi[i] : lo[i],length(word))
    upper=ntuple(i->word[i]==3 ? lo[i] : hi[i],length(word))
    # The endpoint often rules out an entire parameter set. All
    # surviving assignments are still checked on the entire prefix.
    for j in 0:length(target)-1
        work.rows+=1
        i=iszero(j) ? length(target) : j
        application(source[i],word,lower)<=target[i]<=application(source[i],word,upper) || return
    end
    if lo==hi
        emit(copy(lo))
        return
    end
    i=argmax(hi.-lo)
    a,b=lo[i],hi[i]
    middle=(a+b)÷2
    hi[i]=middle
    assignments!(emit,work,word,lo,hi,source,target)
    hi[i]=b
    lo[i]=middle+1
    assignments!(emit,work,word,lo,hi,source,target)
    lo[i]=a
end

function parameters!(emit,work,word,radius,source,target,bounds=nothing)
    if isempty(word)
        charge!(work)
        all(i->fit!(work,source[i],target[i]),eachindex(target)) && emit(Int[])
        return
    end
    !isnothing(bounds) && skip_layer!(bounds,word,radius,work) && return
    for pivot in eachindex(word)
        lo=Int[i==pivot ? radius : word[i]==1 ? 1 : 2 for i in eachindex(word)]
        hi=Int[radius-Int(i<pivot) for i in eachindex(word)]
        all(i->lo[i]<=hi[i] && (word[i]==1 || lo[i]>1),eachindex(word)) || continue
        if isnothing(bounds)
            assignments!(emit,work,word,lo,hi,source,target)
        else
            contract!(emit,bounds,work,word,lo,hi,source,target)
        end
    end
end

# Work in finite layers ordered by parameter bound then syntax depth.
# The identity and prefix sum are the two admissible observation maps.
# A fold can publish only its next increment after undoing the old sum.
function integer_terms(values,work,bounds=nothing)
    cumulative=[0;cumsum(values)]
    if allequal(values)
        charge!(work)
        exact=(;goal=1,port=0,word=String[],args=[first(values)],answer=first(values))
        return NamedTuple[exact],[0,0]
    end
    inputs=(collect(1:length(values)+1),cumulative)
    targets=(values,cumulative[2:end])
    eligible=findall(issorted,collect(targets))
    for radius in 1:max(2length(values),maximum(values))
        for depth in (radius==1 ? 0 : 1):3
            matched=NamedTuple[]
            words=Iterators.product(ntuple(_->eachindex(OPERATORS),depth)...)
            for goal in eligible, (port,source) in pairs(inputs), token in words
                code=reverse(token)
                active=!isnothing(bounds) && bounds.goal==goal && bounds.port==port &&
                    length(bounds.word)==length(code) && all(i->bounds.word[i]==code[i],eachindex(code))
                parameters!(work,code,radius,source,targets[goal],active ? bounds : nothing) do args
                    y=application(last(source),code,args)
                    answer=Int(goal==1 ? y : y-last(cumulative))
                    word=String[OPERATORS[i] for i in code]
                    push!(matched,(;goal,port,word,args,answer))
                end
            end
            isempty(matched) || return matched,[radius,depth]
        end
    end
    NamedTuple[],Int[]
end
