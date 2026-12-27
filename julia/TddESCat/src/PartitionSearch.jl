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
        println(request,delta ? 1 : n)
        println(request,length(unique_columns))
        println(request,slot," ",revision," ",Int(delta))
        println(request,delta ? last(answers) : join(answers,' '))
        for column in unique_columns
            println(request,delta ? last(column) : join(column,' '))
        end
        transmitted=action_payload_bytes("minima",request)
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

# Keep only the common witnessed prefix. A column is reusable on that
# prefix iff every canonical class agrees. Match it once, so the second
# copy of a newly split alias is computed from its original observations.
function gain_prefix(previous,events,groups,answers,columns)
    links=zeros(Int,length(columns))
    isnothing(previous) && return 0,links
    keep=0
    for j in 1:min(length(events),length(previous.events))
        events[j]==previous.events[j] && groups[j]==previous.groups[j] &&
            answers[j]==previous.answers[j] || break
        keep=j
    end
    keep==0 && return 0,links
    prior=previous.columns
    if length(prior)==length(columns) &&
            all(view(a,1:keep)==view(b,1:keep) for (a,b) in zip(prior,columns))
        return keep,collect(eachindex(columns))
    end
    by_prefix=Dict{Vector{Int},Int}()
    for j in eachindex(prior)
        get!(by_prefix,prior[j][1:keep],j)
    end
    for (j,column) in pairs(columns)
        links[j]=pop!(by_prefix,column[1:keep],0)
    end
    keep,links
end

# Interpret only the operand order returned by the released GAP graph.
# A zero slot is vacant and -1 marks an ambiguous value. No row is
# forgotten on withdrawal: a changed prefix drops its summary entirely.
function gain_extension!(learning,seen,keys,values,keep)
    n=length(keys)
    length(seen)==keep || error("Wrong gain prefix summary")
    resize!(seen,n)
    same=true
    for i in keep+1:n
        seen[i]=0
    end
    for i in keep+1:n
        k=keys[i]
        v=values[i]
        1<=k<=n && v>0 || throw(ArgumentError("Unknown gain input"))
        if seen[k]==0
            seen[k]=v
        elseif seen[k]!=v
            same=false
            seen[k]=-1
        end
    end
    count_quotient!(learning,:gain_extension_visits,n-keep)
    same
end

# A successful transport changes no slot on either side. If a later
# observation breaks the guard, the entire unpaid suffix, with all its
# original column values, arrives at the last paid native revision.
function gain_transport(learning,previous,keep,links,groups,origins)
    # The surviving columns can be a permutation or a subset. If the last
    # winner disappeared, its score gives no answer for the new domain.
    winners=findall(i->links[i] in previous.chosen,origins)
    isempty(winners) && return nothing
    count_quotient!(learning,:gain_revision_carried)
    count_quotient!(learning,:gain_extension_suffix,length(groups)-keep)
    count_quotient!(learning,:gain_ties,length(winners))
    winners
end

# A slot belongs to one native connection, never a saved grant. Eviction
# only changes the next request into a complete reconstruction.
function gain_revision!(learning,scope,samples,groups,answers,columns,origins;defer=true,transport=defer)
    transport && !defer && throw(ArgumentError("Extension requires projected gain replies"))
    worker=learning.worker
    events=Tuple{String,String}[(s.before,s.event) for s in samples]
    n=length(groups)
    n==length(events) && allunique(last(e) for e in events) ||
        throw(ArgumentError("Missing or repeated gain source"))
    width=length(columns)
    lock(worker.guard) do
        worker.gain_active || return nothing
        windows=worker.gain_windows
        previous=get(windows,scope,nothing)
        if isnothing(previous) && length(windows)>=128
            empty!(windows)
        end
        slot=isnothing(previous) ? length(windows)+1 : previous.slot
        revision=isnothing(previous) ? 1 : previous.revision+1
        keep,links=gain_prefix(previous,events,groups,answers,columns)
        reuse=count(!iszero,links)
        old=keep==0 ? 0 : length(previous.events)
        seen=nothing
        if transport && 0<old==keep<n && previous.extension>0
            seen=copy(previous.seen)
            keys,vals=previous.extension==1 ? (groups,answers) : (answers,groups)
            if gain_extension!(learning,seen,keys,vals,keep) && reuse==width &&
                    isopen(worker.process.in) && process_running(worker.process)
                carried=gain_transport(learning,previous,keep,links,groups,origins)
                isnothing(carried) || return carried
            end
        end
        request=IOBuffer()
        println(request,n)
        println(request,0)
        println(request,-length(origins))
        identity=keep>0 && all(i->links[i]==i,eachindex(links))
        alias=keep>0 && origins==previous.origins
        flags=Int(identity)+2Int(alias)+4Int(defer)+8Int(transport)
        println(request,slot," ",revision," ",keep," ",width," ",flags)
        identity || println(request,join(links,' '))
        # Fixed widths make the edited part one line, even for pure
        # withdrawal. Omit both identity projections when valid.
        for col in (groups,answers), j in keep+1:n
            print(request,' ',col[j])
        end
        for (column,link) in zip(columns,links), j in (link==0 ? 1 : keep+1):n
            print(request,' ',column[j])
        end
        if !alias
            for item in origins
                print(request,' ',item)
            end
        end
        println(request)
        size=action_payload_bytes("gain_select",request)
        fields=action_exchange(worker,request,"gain_select")
        if fields==[0]
            empty!(windows)
            worker.gain_active=false
            count_quotient!(learning,:gain_revision_unavailable)
            return nothing
        end
        added=n*(width+1)-keep*(reuse+1)
        removed=(old-keep)*(reuse+1)
        score=transport ? 11 : defer ? 10 : 7
        length(fields)>score && fields[1:6]==[revision,keep,width,reuse,added,removed] &&
            0<fields[score]<=n*(n-1)÷2 || error("Invalid gain revision")
        extension=transport ? fields[10] : 0
        extension in 0:2 && (!transport || keep==0 || extension==previous.extension) ||
            error("Changed gain extension program")
        skipped,restored,omitted=defer ? (fields[7],fields[8],fields[9]) : (0,0,0)
        0<=skipped<=n*width-keep*reuse && 0<=restored<=keep*reuse &&
            0<=omitted<=(old-keep)*reuse || error("Invalid deferred gain charge")
        positions=fields[score+1:end]
        issorted(positions) && allunique(positions) &&
            1<=first(positions)<=last(positions)<=(defer ? width : length(origins)) ||
            error("Invalid gain definitions")
        chosen=BitSet(defer ? positions : origins[positions])
        winners=findall(in(chosen),origins)
        isempty(winners) && error("Uncovered gain column")
        defer || winners==positions || error("Dropped equivalent gain definition")
        count_quotient!(learning,:gain_revision_positions,length(positions))
        if extension>0 && isnothing(seen)
            seen=Int[]
            keys,vals=extension==1 ? (groups,answers) : (answers,groups)
            gain_extension!(learning,seen,keys,vals,0)
        end
        windows[scope]=(;slot,revision,groups,answers,columns,events,origins,extension,chosen,seen,best=fields[score])
        count_quotient!(learning,:gain_revision_aliases,alias ? length(origins) : 0)
        count_quotient!(learning,:gain_requests)
        count_quotient!(learning,:gain_revision_requests)
        count_quotient!(learning,:gain_revision_prefixes,Int(keep>0))
        count_quotient!(learning,:gain_revision_cold,Int(keep==0))
        count_quotient!(learning,:gain_revision_reused_columns,reuse)
        count_quotient!(learning,:gain_revision_added,added)
        count_quotient!(learning,:gain_revision_removed,removed)
        count_quotient!(learning,:gain_revision_full,n*(width+1))
        count_quotient!(learning,:gain_revision_payload,size)
        count_quotient!(learning,:gain_revision_deferred,skipped)
        count_quotient!(learning,:gain_revision_restored,restored)
        count_quotient!(learning,:gain_revision_unmaterialized,omitted)
        count_quotient!(learning,:gain_row_visits,2*(added+removed-skipped+restored-omitted))
        count_quotient!(learning,:gain_ties,length(winners))
        winners
    end
end

# Candidates are produced only for a concrete conflicting pair. Build
# each observed column once, before sending numeric evidence. If the
# entire domain induces a single partition, every definition is tied
# by construction and no ranking is needed.
function separating_reads(learning,groups,columns,answers;scope=nothing,samples=nothing)
    n=length(groups)
    n==length(answers)>0 || throw(ArgumentError("unaligned read target"))
    index=Dict{Vector{Int},Int}()
    representatives=Vector{Int}[]
    origins=Int[]
    for column in columns
        length(column)==n || throw(ArgumentError("unaligned candidate"))
        key=quotient_codes(column)
        id=get!(index,key) do
            push!(representatives,key)
            length(representatives)
        end
        push!(origins,id)
    end
    isempty(origins) && return Int[]
    if !isnothing(learning)
        count_quotient!(learning,:gain_definitions,length(origins))
        count_quotient!(learning,:gain_partitions,length(index))
    end
    length(index)==1 && return collect(eachindex(origins))
    if isnothing(learning)
        # Standalone, worker-free reference tests.
        scores=[distinction_gain(groups,column,answers) for column in representatives]
        return findall(==(maximum(scores)),scores[origins])
    end
    worker=learning.worker
    # Bound resident state only. Larger questions still run the entire
    # stateless method, with every original definition and source.
    # GAP lists for (group, key, answer) are sparse. A single high
    # canonical label can still reserve n positions per populated node.
    if !isnothing(scope) && !isnothing(samples) && n<=512 && length(origins)<=8192 &&
            n*(1+length(index))<=8192 && n*n*(1+length(index))<=65536
        result=gain_revision!(learning,scope,samples,quotient_codes(groups),quotient_codes(answers),
            representatives,origins)
        isnothing(result) || return result
    end
    request=IOBuffer()
    println(request,n)
    println(request,0) # return both schedule and execution costs
    println(request,length(origins))
    println(request,join(quotient_codes(groups),' '))
    println(request,join(quotient_codes(answers),' '))
    println(request,length(index))
    println(request,join(Iterators.flatten(representatives),' '))
    println(request,join(origins,' '))
    result=action_exchange(worker,request,"gain_select")
    length(result)>=13 || error("missing separating definitions")
    width,nodes,best,mode,scanned,examined,pairs,enabled,reused,probed,built,residual=result[1:12]
    winners=result[13:end]
    width==length(index) && nodes==2width+2 && 0<best<=n*(n-1)÷2 &&
        issorted(winners) && allunique(winners) && 1<=first(winners)<=last(winners)<=length(origins) ||
        error("invalid gain image or work")
    0<=pairs<=examined<=scanned*(scanned-1)÷2 && 0<=scanned<=n &&
        ((mode==0 && scanned==0) || (mode==1 && scanned==n) || (mode==2 && scanned>0) ||
         (mode==3 && scanned==n && examined==0)) || error("invalid pair work")
    # The host has already assigned consecutive labels in first occurrence
    # order. Keep term construction, label checks and actual evaluation separate.
    if enabled==1
        mode!=0 && reused==width && probed in (0,2,n+2) &&
            built==(mode==2 ? nodes : 0) && residual==(mode==3 ? nodes-1 : 0) &&
            (mode!=3 || probed==n+2) || error("invalid scheduled gain work")
    else
        enabled==reused==probed==residual==0 && mode!=3 && built==nodes ||
            error("invalid restored gain work")
    end
    selected=BitSet(origins[winners])
    findall(in(selected),origins)==winners || error("dropped tied read definition")
    count_quotient!(learning,:gain_requests)
    histograms=mode==1 ? 0 : built+residual
    count_quotient!(learning,:gain_histograms,histograms)
    count_quotient!(learning,:gain_row_visits,n*histograms)
    count_quotient!(learning,:gain_schedule_requests,enabled)
    count_quotient!(learning,:gain_reused_columns,reused)
    count_quotient!(learning,:gain_guard_visits,probed)
    count_quotient!(learning,:gain_nodes_planned,nodes)
    count_quotient!(learning,:gain_nodes_built,built)
    count_quotient!(learning,:gain_restricted_uses,Int(mode==3))
    count_quotient!(learning,:gain_restricted_histograms,residual)
    count_quotient!(learning,:gain_pair_rows,mode==3 ? 0 : scanned)
    count_quotient!(learning,:gain_pair_tests,examined)
    count_quotient!(learning,:gain_pair_comparisons,mode==1 ? pairs*width : 0)
    count_quotient!(learning,:gain_pair_uses,Int(mode==1))
    count_quotient!(learning,:gain_pair_fallbacks,Int(mode==2))
    count_quotient!(learning,:gain_ties,length(winners))
    winners
end
