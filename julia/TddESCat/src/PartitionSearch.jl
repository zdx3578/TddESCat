# The kernel sees one canonical column per observed partition. Definitions
# remain separate and are materialized only for minimal explanations.
function partition_search(worker,columns,answers;scope=nothing)
    n=length(answers)
    dense_quotient_column(answers,n) || throw(ArgumentError("invalid answer domain"))
    unique_columns=Vector{Int}[]
    programs=Vector{Int}[]
    by_partition=Dict{Vector{Int},Int}()
    for (j,column) in pairs(columns)
        length(column)==n || throw(ArgumentError("unaligned evidence"))
        normalized=quotient_codes(column)
        maximum(normalized)==1 && continue
        k=get!(by_partition,normalized) do
            push!(unique_columns,normalized)
            push!(programs,Int[])
            length(unique_columns)
        end
        push!(programs[k],j)
    end
    fields,transmitted,delta=lock(worker.guard) do
        windows=worker.search_windows
        previous=get(windows,scope,nothing)
        if isnothing(previous) && !isnothing(scope) && length(windows)>=512
            # The next full write overwrites any evicted native slot.
            empty!(windows)
        end
        slot=isnothing(scope) ? 0 : isnothing(previous) ? length(windows)+1 : previous.slot
        revision=isnothing(previous) ? 1 : previous.revision+1
        # The scope is a cache hint only. Compare the full canonical
        # prefix to survive withdrawal, rebinding, GC and session resets.
        delta=!isnothing(previous) && length(previous.answers)+1==n &&
            previous.answers==view(answers,1:n-1) &&
            length(unique_columns)==length(previous.columns) &&
            all(old==view(new,1:n-1) for (old,new) in zip(previous.columns,unique_columns))
        request=IOBuffer()
        println(request,"9 ",delta ? 1 : n)
        println(request,length(unique_columns))
        println(request,slot," ",revision," ",Int(delta))
        println(request,delta ? last(answers) : join(answers,' '))
        for column in unique_columns
            println(request,delta ? last(column) : join(column,' '))
        end
        transmitted=position(request)
        fields=action_exchange(worker,request,"minima")
        if !isnothing(scope)
            windows[scope]=(;slot,revision,columns=unique_columns,answers=copy(answers))
        end
        fields,transmitted,delta
    end
    length(fields)>=7 || error("incomplete minimal distinctions")
    count,queued,pruned,nodes,asks,constructed,tested=fields[1:7]
    0<=pruned<=queued && 0<=count<=queued-pruned && (1<=tested<=nodes || delta && queued==tested==0) &&
        0<=constructed<=asks && nodes<=1+constructed || error("invalid search ledger")
    cursor=8
    solutions=NamedTuple[]
    for _ in 1:count
        width=fields[cursor]
        cursor+=1
        0<=width<=length(programs) && cursor+3width<=length(fields)+1 ||
            error("invalid minimal key width")
        key=fields[cursor:cursor+width-1]
        cursor+=width
        issorted(key) && allunique(key) && all(j->checkbounds(Bool,programs,j),key) ||
            error("unknown or duplicate distinction")
        # Check the original rows for every deletion. No marginal test
        # can establish sufficiency for a conjunction.
        witnesses=Tuple{Int,Int}[]
        for omitted in key
            a,b=fields[cursor],fields[cursor+1]
            cursor+=2
            1<=a<b<=n && answers[a]!=answers[b] &&
                all(j->(unique_columns[j][a]!=unique_columns[j][b])==(j==omitted),key) ||
                error("invalid distinction witness")
            push!(witnesses,(a,b))
        end
        joint=joint_column(unique_columns[key],n)
        quotient_conflict([joint],answers)==(0,0) || error("insufficient read program")
        push!(solutions,(;aliases=programs[key],witnesses,joint))
    end
    cursor==length(fields)+1 || error("trailing minimal distinctions")
    (;solutions,columns=length(columns),unique_columns=length(programs),
        queued,pruned,nodes,asks,constructed,tested,transmitted,delta)
end

function materialize_minima(search)
    keys=Vector{Int}[]
    for solution in search.solutions
        for recipe in Iterators.product(solution.aliases...)
            push!(keys,sort!(collect(Int,recipe)))
        end
    end
    sort!(keys;by=key->(length(key),key))
end

# Count unordered conflicting pairs by inclusion-exclusion. group denotes
# the already determined part of the input, independent of the candidate.
function distinction_gain(group,reading,target)
    length(group)==length(reading)==length(target) || throw(ArgumentError("unaligned readout"))
    groups=Dict{Int,Int}()
    read=Dict{Tuple{Int,Int},Int}()
    goal=Dict{Tuple{Int,Int},Int}()
    both=Dict{NTuple{3,Int},Int}()
    function bump!(d,k)
        count=get(d,k,0)
        d[k]=count+1
        count
    end
    total=0
    for i in eachindex(group,reading,target)
        g,r,t=group[i],Int(reading[i]),target[i]
        total+=bump!(groups,g)-bump!(read,(g,r))-bump!(goal,(g,t))+bump!(both,(g,r,t))
    end
    total
end

# The lexicographically first differing input pair can be located in
# linear time from two representatives per output class. Do not enumerate
# all pairs just to ask whether the old language is expressive enough.
function differing_input_pair(inputs,group,answers)
    first=Dict{Int,Int}()
    alternate=Dict{Int,Int}()
    aliased=Dict{Int,Int}()
    best=nothing
    for i in eachindex(inputs)
        g=group[i]
        j=get!(first,g,i)
        if answers[i]==answers[j]
            if inputs[i].frame!=inputs[j].frame
                get!(alternate,g,i)
            end
        else
            if inputs[i].frame!=inputs[j].frame
                pair=(j,i)
                (isnothing(best) || pair<best) && (best=pair)
            else
                get!(aliased,g,i)
            end
        end
    end
    for (g,i) in alternate
        haskey(aliased,g) || continue
        pair=minmax(i,aliased[g])
        (isnothing(best) || pair<best) && (best=pair)
    end
    best
end
