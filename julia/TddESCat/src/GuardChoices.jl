# Each bit denotes a subset of the original variable indices. An alias
# group contributes one index, not all of them. Groups can split at the
# next query, so their numbers are never compared across commands.
function guard_column(g)
    indices=collect(Iterators.flatten(g.aliases))
    all(!isempty,g.aliases) && allunique(indices) &&
        all(i->i isa Int && 1<=i<=length(g.ops),indices) ||
        throw(ArgumentError("Invalid alias partition"))
    domain=big(0)
    cells=[big(0) for _ in 1:3]
    for a in g.alternatives
        !isempty(a.key) && allunique(a.key) &&
            all(i->i isa Int && i in eachindex(g.aliases),a.key) &&
            (isnothing(a.answer) || a.answer isa Int && a.answer in (1,2)) ||
            throw(ArgumentError("Invalid binary key"))
        keys=big(1)
        for j in a.key
            expanded=big(0)
            for i in g.aliases[j]
                expanded|=keys<<(1<<(i-1))
            end
            keys=expanded
        end
        iszero(keys&domain) || throw(ArgumentError("Duplicate explanation"))
        domain|=keys
        cells[something(a.answer,3)]|=keys
    end
    (g.status=="disagreement")==(!iszero(cells[1]) && !iszero(cells[2])) ||
        throw(ArgumentError("Unjustified binary conflict"))
    (;domain,cells)
end

function guard_indices(bits)
    result=Int[]
    while !iszero(bits)
        j=trailing_zeros(bits)
        push!(result,j)
        bits&=bits-1
    end
    result
end

# Only an explicit opposition counts. Multiple opposing answers on the
# same pair of rows are one conflict but can leave several commands open.
function guard_ranking(columns,menu,queries)
    parts=[first(columns).domain]
    for column in columns
        next=BigInt[]
        for part in parts, cell in column.cells
            hit=part&cell
            iszero(hit) || push!(next,hit)
        end
        parts=next
    end
    sort!(parts;by=trailing_zeros)
    classes=NamedTuple[]
    edges=fill(big(0),length(parts))
    flags=[big(1)<<(i-1) for i in eachindex(parts)]
    stops=fill(big(0),length(menu))
    moves=copy(stops)
    for (i,part) in pairs(parts)
        answers=Union{Int,Nothing}[]
        for (j,column) in pairs(columns)
            if !iszero(column.cells[1]&part)
                stops[j]|=flags[i]
                push!(answers,1)
            elseif !iszero(column.cells[2]&part)
                moves[j]|=flags[i]
                push!(answers,2)
            else
                push!(answers,nothing)
            end
        end
        push!(classes,(;masks=guard_indices(part),answers))
    end
    for j in eachindex(menu)
        for i in guard_indices(stops[j])
            edges[i+1]|=moves[j]
        end
        for i in guard_indices(moves[j])
            edges[i+1]|=stops[j]
        end
    end
    cache=Dict{BigInt,Tuple{Int,Int}}()
    function cost(alive)
        get!(cache,alive) do
            degree=sum(i->count_ones(edges[i+1]&alive),guard_indices(alive);init=0)
            pending=count(j->!iszero(stops[j]&alive) && !iszero(moves[j]&alive),eachindex(menu))
            (degree÷2,pending)
        end
    end
    full=(big(1)<<length(parts))-1
    ranking=NamedTuple[]
    for j in queries
        # Exclude known opponents only. Missing fibres enter both branches.
        outcomes=map(1:2) do value
            live=full ⊻ (value==1 ? moves[j] : stops[j])
            (;value,survivors=guard_indices(live).+1,cost=cost(live))
        end
        push!(ranking,(;command=menu[j],outcomes,worst=maximum(x.cost for x in outcomes)))
    end
    best=minimum(r.worst for r in ranking)
    (;menu,classes,before=cost(full),ranking,preferred=Command[r.command for r in ranking if r.worst==best])
end

"""Compare tied move/stay experiments of one bound model. No control qualification."""
function guard_choices(calls)
    usable=[c for c in calls if !isnothing(c.guard) && isempty(c.outside)]
    queries=findall(c->c.purpose=="moves" && c.guaranteed==1,usable)
    length(queries)>=2 || return nothing
    menu=Command[c.command for c in usable]
    allunique(menu) || throw(ArgumentError("Duplicate command"))
    base=first(usable).guard
    domain=nothing
    columns=NamedTuple[]
    for c in usable
        g=c.guard
        1<=length(g.ops)<=11 && isempty(g.omitted) &&
            g.status in ("defined","outside_image","disagreement") &&
            g.ops==base.ops && g.depth==base.depth && g.slots==base.slots && g.basis==base.basis ||
            return nothing
        column=guard_column(g)
        !iszero(column.domain) && (isnothing(domain) || domain==column.domain) || return nothing
        domain=column.domain
        push!(columns,column)
    end
    all(j->usable[j].guard.status=="disagreement",queries) ||
        throw(ArgumentError("Ineligible probe"))
    guard_ranking(columns,menu,queries)
end

# Keep the original winning model and priority class. Every alternative
# here has the same active sources, purpose and primary exclusion bound.
function refine_guard_trial(trial,models,anchor,before,invalid)
    (isnothing(trial) || trial.kind!="moves" || trial.guaranteed!=1 ||
        trial.problem in invalid || trial.binding in invalid || trial.id in invalid) && return trial
    row=only(r for r in models if r.id==trial.id)
    count(c->c.purpose=="moves" && c.guaranteed==1,row.predictions)>=2 || return trial
    (;id,slots,evidence)=row
    function link(call)
        raw=Base.structdiff(call,(;composition=nothing))
        problem=T.semantic_hash((anchor,id,call.command))
        binding=T.semantic_hash((before,problem,slots,trial.sources,evidence,raw))
        (;problem,binding)
    end
    function allowed(call)
        isempty(invalid) && return true
        x=link(call)
        x.problem ∉ invalid && x.binding ∉ invalid
    end
    candidates=filter(allowed,row.predictions)
    table=guard_choices(candidates)
    isnothing(table) && return trial
    old=first(table.ranking)
    old.command==trial.command || error("Changed primary experiment order")
    all(r->r.worst==old.worst,table.ranking) && return trial
    chosen=first(table.preferred)
    probe=only(c for c in candidates if c.command==chosen)
    best=only(r for r in table.ranking if r.command==chosen)
    choice=(;seal=T.semantic_hash(table),original=trial.command,table.before,
        initial=old.worst,best.worst,branches=[o.cost for o in best.outcomes],
        classes=length(table.classes),probes=length(table.ranking))
    merge(trial,link(probe),(;command=chosen,choice))
end
