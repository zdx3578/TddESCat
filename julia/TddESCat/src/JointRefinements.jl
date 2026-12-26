# One observation can permit several dispositions. A block is safe to
# merge only when their whole intersection is inhabited. In particular a
# minimal obstruction need not be a pair. Columns describe observed values,
# never the disposition of the new input.
function common_choices(choices,indices)
    live=copy(choices[first(indices)])
    for i in Iterators.drop(indices,1)
        intersect!(live,choices[i])
        isempty(live) && break
    end
    return live
end

function joint_obstruction(choices,indices)
    isempty(common_choices(choices,indices)) || return nothing
    core=copy(indices)
    for i in Iterators.reverse(indices)
        length(core)==1 && break
        trial=filter(!=(i),core)
        isempty(common_choices(choices,trial)) && (core=trial)
    end
    return core
end

function first_obstruction(columns,choices,projection,scans)
    blocks=Dict{Vector{Int},Vector{Int}}()
    for i in eachindex(choices)
        value=Int[columns[k][i] for k in projection]
        push!(get!(Vector{Int},blocks,value),i)
    end
    best=nothing
    width=length(columns)+1
    for group in sort!(collect(values(blocks));by=first)
        length(group)>1 || continue
        # A binary disagreement with a unique distinguishing column
        # forces that read. Scan only within unsolved blocks and stop
        # once adding another pair cannot narrow the branching factor.
        isempty(common_choices(choices,group)) || continue
        for (u,i) in pairs(group),v in 1:u-1
            k=group[v]
            isdisjoint(choices[i],choices[k]) || continue
            scans[]+=1
            n=0
            for col in columns
                n+=col[i]!=col[k]
                n>=width && break
            end
            if n<width
                width=n
                best=[k,i]
                n<=1 && return best
            end
        end
        # Pairwise overlap does not license merging a whole block.
        isnothing(best) && return joint_obstruction(choices,group)
    end
    return best
end

# The children of a failed projection need only split its particular
# obstruction. Breadth first search visits all strict subsets first. A
# successful projection therefore removes its whole upward closure.
function joint_refinements(columns,choices;limit=4096)
    all(c->length(c)==length(choices),columns) || throw(DimensionMismatch("Unaligned joint evidence"))
    all(c->!isempty(c),choices) || throw(ArgumentError("Unresolved isolated observation"))
    limit>=1 || throw(ArgumentError("No refinement search allowed"))
    queue=[Int[]]
    visited=Set(queue)
    minimal=Vector{Int}[]
    first_conflict=Int[]
    checked=0
    scans=Ref(0)
    for candidate in queue
        any(p->issubset(p,candidate),minimal) && continue
        checked+=1
        conflict=first_obstruction(columns,choices,candidate,scans)
        if isnothing(conflict)
            push!(minimal,candidate)
            continue
        end
        isempty(candidate) && (first_conflict=conflict)
        separated=false
        for (k,column) in pairs(columns)
            any(i->column[i]!=column[first(conflict)],conflict) || continue
            separated=true
            next=sort!([candidate;k])
            next in visited && continue
            any(p->issubset(p,next),minimal) && continue
            length(queue)<limit || return (;status="limited",first_conflict,checked,pairs_scanned=scans[],minimal=Vector{Int}[])
            push!(visited,next)
            push!(queue,next)
        end
        # This core cannot be split by *any* conjunction in the vocabulary.
        separated || return (;status="inseparable",first_conflict,checked,pairs_scanned=scans[],minimal=Vector{Int}[])
    end
    return (;status="complete",first_conflict,checked,pairs_scanned=scans[],minimal=sort!(minimal))
end

# Only rows whose assignments could coincide can block a projection.
# Unknown readings are represented as wildcards. Follow observed branches
# with the missing rows shared, without constructing all possible worlds.
function compatible_obstruction(columns,choices,key,rows=collect(eachindex(choices)),depth=1)
    length(rows)<=1 && return nothing
    !isempty(common_choices(choices,rows)) && return nothing
    if depth>length(key)
        cover=Int[first(rows)]
        common=copy(choices[first(rows)])
        for i in Iterators.drop(rows,1)
            issubset(common,choices[i]) && continue
            push!(cover,i)
            intersect!(common,choices[i])
            isempty(common) && break
        end
        return joint_obstruction(choices,cover)
    end
    groups=Dict{Int,Vector{Int}}()
    missing=Int[]
    for i in rows
        value=columns[key[depth]][i]
        if isnothing(value)
            push!(missing,i)
        else
            push!(get!(Vector{Int},groups,value),i)
        end
    end
    length(groups)<=1 && return compatible_obstruction(columns,choices,key,rows,depth+1)
    # Fix a deterministic order independent of Dict bucket placement and
    # of which attribute was tested first.
    best=nothing
    for group in sort!(collect(values(groups));by=first)
        block=isempty(missing) ? group : sort!([group;missing])
        !isnothing(best) && first(block)>first(best) && continue
        core=compatible_obstruction(columns,choices,key,block,depth+1)
        isnothing(core) && continue
        (isnothing(best) || isless(core,best)) && (best=core)
    end
    return best
end

function obstruction_proof(choices,core)
    length(core)>1 && isempty(common_choices(choices,core)) || error("Invalid joint obstruction")
    restored=map(core) do row
        answers=sort!(collect(common_choices(choices,filter(!=(row),core))))
        isempty(answers) && error("Redundant member in a joint witness")
        (;row,answers)
    end
    return (;core,restored)
end

function projection_deletions(columns,choices,key)
    return map(key) do column
        smaller=filter(!=(column),key)
        core=compatible_obstruction(columns,choices,smaller)
        isnothing(core) && error("Claimed necessary attribute was removable")
        (;column,obstruction_proof(choices,core)...)
    end
end

"""Search a finite joint outcome table with an explicit, source-bound continuation.

A hidden value can block an answer but cannot supply a negative label.
Only a complete observed separation can be published. The continuation
remembers precisely which failed block to expand, not a cost-free restart.
"""
function witnessed_joint_refinements(columns,choices;bindings,limit=4096,resume=nothing)
    n=length(choices)
    length(bindings)==n && allunique(bindings) || throw(ArgumentError("Unbound joint row"))
    all(c->length(c)==n,columns) || throw(DimensionMismatch("Unaligned joint evidence"))
    limit isa Int && limit>0 || throw(ArgumentError("Invalid joint work allowance"))
    missing=[(j,i) for (j,col) in pairs(columns) for i in eachindex(col) if isnothing(col[i])]
    all(col->all(v->isnothing(v) || v isa Int,col),columns) || throw(ArgumentError("Expected local class indices"))
    unread=findall(isnothing,choices)
    inconsistent=findall(r->!isnothing(r) && isempty(r),choices)
    initial=isempty(inconsistent) ? (n==0 || !isempty(unread) ? "missing_output" : nothing) : "inconsistent_row"
    function result(status;minimal=Vector{Int}[],deletions=NamedTuple[],first=nothing,cursor=nothing,checked=0)
        return (;status,unread,inconsistent,missing,minimal,deletions,first,cursor,checked)
    end
    isnothing(initial) || return result(initial)
    identity=semantic_hash((;bindings,columns,choices=[sort!(collect(c)) for c in choices]))
    if isnothing(resume)
        queue=[Int[]]
        solutions=Vector{Int}[]
        at=1
        checked=0
        obstruction=nothing
    else
        resume.body.identity==identity && resume.seal==semantic_hash(resume.body) ||
            error("Changed joint observations or continuation")
        queue=deepcopy(resume.body.queue)
        solutions=deepcopy(resume.body.solutions)
        at=resume.body.at
        checked=resume.body.checked
        obstruction=resume.body.obstruction
    end
    worker=NativeActionCategory.CHANNEL[]
    if !isnothing(worker)
        trial=native_joint_search(worker,columns,choices,limit,queue,solutions,at,checked)
        (;at,checked,queue,minimal)=trial
        if !isempty(trial.core) && (isnothing(obstruction) || trial.status==3)
            obstruction=obstruction_proof(choices,trial.core)
        end
        if trial.status==2
            body=(;identity,queue,solutions=minimal,at,checked,obstruction)
            return result("limited";first=obstruction,cursor=(;body,seal=semantic_hash(body)),checked)
        elseif trial.status==3
            incomplete=any(c->any(i->isnothing(c[i]),trial.core),columns)
            return result(incomplete ? "missing_read" : "inseparable";first=obstruction,checked)
        end
        witness=0
        deletions=NamedTuple[]
        for key in minimal
            remove=map(key) do column
                witness+=1
                core=trial.witnesses[witness]
                all(j->j==column || allequal(columns[j][i] for i in core if !isnothing(columns[j][i])),key) ||
                    error("Deletion proof mixes incompatible rows")
                (;column,obstruction_proof(choices,core)...)
            end
            push!(deletions,(;key,remove))
        end
        witness==length(trial.witnesses) || error("Unexpected joint witnesses")
        status=isempty(missing) || any(isempty,minimal) ? "complete" : "missing_read"
        return result(status;minimal,deletions,first=obstruction,checked)
    end
    isnothing(LIVE_AUTHORITY[]) || error("Missing native joint search")
    visited=Set(queue)
    spent=0
    while at<=length(queue)
        key=queue[at]
        if any(other->issubset(other,key),solutions)
            at+=1
            continue
        end
        if spent>=limit
            body=(;identity,queue,solutions,at,checked,obstruction)
            return result("limited";first=obstruction,cursor=(;body,seal=semantic_hash(body)),checked)
        end
        at+=1
        spent+=1
        checked+=1
        core=compatible_obstruction(columns,choices,key)
        if isnothing(core)
            push!(solutions,key)
            continue
        end
        isnothing(obstruction) && (obstruction=obstruction_proof(choices,core))
        split=false
        # A separating extension must distinguish this very conflict.
        for (j,col) in pairs(columns)
            j in key && continue
            values=(col[i] for i in core if !isnothing(col[i]))
            allequal(values) && continue
            split=true
            child=sort!([key;j])
            child in visited && continue
            any(other->issubset(other,child),solutions) && continue
            push!(queue,child)
            push!(visited,child)
        end
        if !split
            incomplete=any(c->any(i->isnothing(c[i]),core),columns)
            return result(incomplete ? "missing_read" : "inseparable";first=obstruction_proof(choices,core),checked)
        end
    end
    minimal=sort!(solutions)
    deletions=NamedTuple[(;key,remove=projection_deletions(columns,choices,key)) for key in minimal]
    # Robust solutions can guide further observation. Incomplete inputs
    # never certify a complete set of minimal actual-world projections.
    status=isempty(missing) || any(isempty,minimal) ? "complete" : "missing_read"
    return result(status;minimal,deletions,first=obstruction,checked)
end

# Only numerical classes cross the protocol. The continuation remains bound
# to the full original observations and source bindings in the host.
function native_joint_search(worker,columns,choices,limit,queue,solutions,at,checked)
    input=IOBuffer()
    println(input,"56 ",length(choices))
    println(input,join((length(columns),limit,at,checked,length(queue),length(solutions)),' '))
    for col in columns
        labels=Dict{Int,Int}()
        for value in col
            print(input,isnothing(value) ? 0 : get!(labels,value,length(labels)+1),' ')
        end
        println(input)
    end
    classes=Dict{Any,Int}()
    for answers in choices
        println(input,length(answers))
        println(input,join((get!(classes,a,length(classes)+1) for a in answers),' '))
    end
    for keys in (queue,solutions), key in keys
        println(input,length(key))
        println(input,join(key,' '))
    end
    raw=NativeActionCategory.exchange(worker,input,"joint_search")
    status,next,done=raw[1:3]
    status in 1:3 && checked<=done<=big(checked)+limit || error("Invalid joint progress")
    offset=3
    function readset()
        n=raw[offset+1]
        n>=0 && n<=length(raw)-offset-1 || error("Invalid joint result row")
        ids=raw[offset+2:offset+1+n]
        offset+=n+1
        issorted(ids) && allunique(ids) || error("Unordered joint key")
        ids
    end
    function readgroups()
        offset+=1
        count=raw[offset]
        0<=count<=length(raw)-offset || error("Invalid joint result count")
        [readset() for _ in 1:count]
    end
    core=readset()
    pending=readgroups()
    minimal=readgroups()
    witnesses=readgroups()
    offset==length(raw) || error("Trailing joint proof data")
    status==2 && !(at<=next<=length(pending)) && error("Lost pending joint projection")
    for keys in (pending,minimal), key in keys
        all(i->i in eachindex(columns),key) || error("Invalid joint column")
    end
    (;status,at=next,checked=done,core,queue=pending,minimal,witnesses)
end
