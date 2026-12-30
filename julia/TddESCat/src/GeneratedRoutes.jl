"""Pure programs for comparing experiments, inverse images and guarded handoffs.

Only the existing arbiter and the public permission handler may issue commands.
All inputs to the finite diagrams are values available at the sealed prefix.
"""
module GeneratedRoutes
using ..TddESCat: NativeActionCategory, AdjacentEffects, semantic_hash, action_key, click_action,
    service_question_key, grid_to_screen, receipt_query_boundary, action_object_owner, response_source_roots
const N=NativeActionCategory
const A=AdjacentEffects
const Command=NTuple{3,Int}
const Point=NTuple{2,Int}
const Clause=NTuple{3,Int}

# A finite graph freely generates paths. A transformation must commute on
# every generator, including parallel ones, with the same map at each object.
function transport(parts,signature,arrows)
    finite(row,n,m)=length(row)==n && all(v->v isa Int && 1<=v<=m,row)
    all(p->p.size isa Int && p.size>0 && !isempty(p.image) &&
        finite(p.image,length(p.image),p.size),parts) || throw(ArgumentError("invalid component"))
    all(e->length(e)==2 && all(i->i isa Int && i in eachindex(parts),e),signature) ||
        throw(ArgumentError("unbound transport object"))
    slots=sort!(collect(arrows);by=r->r.slot)
    seen=Int[]
    squares=NamedTuple[]
    failures=NTuple{4,Int}[]
    worker=N.CHANNEL[]
    io=IOBuffer()
    if !isnothing(worker) && !isempty(slots)
        println(io,length(slots))
        println(io,3)
    end
    for r in slots
        i=r.slot
        i isa Int && i in eachindex(signature) && (isempty(seen) || i>last(seen)) ||
            throw(ArgumentError("duplicate or foreign generator"))
        push!(seen,i)
        u,v=parts[first(signature[i])],parts[last(signature[i])]
        dims=(length(u.image),length(v.image),u.size,v.size)
        finite(r.left,dims[1],dims[2]) && finite(r.right,dims[3],dims[4]) ||
            throw(ArgumentError("non-composable transport"))
        if !isnothing(worker)
            for values in (dims,r.left,u.image,v.image,r.right)
                println(io,join(values,' '))
            end
        end
        left=Int[v.image[x] for x in r.left]
        right=Int[r.right[x] for x in u.image]
        push!(squares,(slot=i,left=left,right=right))
        for j in eachindex(left)
            left[j]==right[j] || push!(failures,(i,j,left[j],right[j]))
        end
    end
    if !isnothing(worker) && !isempty(slots)
        answer=N.exchange(worker,io,"squares")
        cursor=0
        for row in squares, values in (row.left,row.right)
            cursor+length(values)<=length(answer) && view(answer,cursor+1:cursor+length(values))==values ||
                error("CAP transport changed a path")
            cursor+=length(values)
        end
        cursor==length(answer) || error("trailing transport witnesses")
    end
    missing=setdiff(collect(eachindex(signature)),seen)
    status=!isempty(failures) ? :rejected : isempty(missing) ? :natural : :partial
    (;status,missing,squares,failures)
end

# Join only matching occurrences. The finite kernel returns the two legs of
# the pullback and the quotient onto actual endpoints, not the full product.
function compose(left,right)
    index=Dict{Int,Vector{Int}}()
    for (j,(y,_)) in pairs(right)
        push!(get!(Vector{Int},index,y),j)
    end
    paths=NTuple{2,Int}[]
    for (i,(_,y)) in pairs(left), j in get(index,y,())
        push!(paths,(i,j))
    end
    endpoints=NTuple{2,Int}[(left[i][1],right[j][2]) for (i,j) in paths]
    image=sort!(unique(endpoints))
    ids=Dict(x=>k for (k,x) in pairs(image))
    witnesses=NTuple{3,Int}[(i,j,ids[endpoints[k]]) for (k,(i,j)) in pairs(paths)]
    worker=N.CHANNEL[]
    if !isnothing(worker) && !isempty(paths)
        io=IOBuffer()
        n=length(left)
        middle=N.labels(vcat(last.(left),first.(right)))
        println(io,n)
        println(io,4)
        println(io,length(right),' ',maximum(middle))
        for col in (N.labels(first.(left)),view(middle,1:n),view(middle,n+1:length(middle)),N.labels(last.(right)))
            println(io,join(col,' '))
        end
        out=N.exchange(worker,io,"squares")
        k=length(paths)
        length(out)==1+3k && first(out)==k || error("incomplete pullback")
        native=sort!([(out[1+i],out[1+k+i],out[1+2k+i]) for i in 1:k])
        all(native[i][1:2]==paths[i] for i in 1:k) &&
            N.labels(last.(native))==N.labels(endpoints) || error("different relational image")
    end
    left_open=setdiff(collect(eachindex(left)),first.(paths))
    right_open=setdiff(collect(eachindex(right)),last.(paths))
    (;image,witnesses,left_open,right_open)
end

function joint(access,rows,memo)
    active=findall(identity,access)
    selected=filter(i->all(==(1),rows[i]),active)
    unknown=filter(i->0 in rows[i] && !(-1 in rows[i]),active)
    if !isnothing(N.CHANNEL[])
        answer=A.goal_fiber(access,rows;resolve=memo)
        selected==answer.selected && unknown==answer.unknown || error("different command fibre")
        core=answer.core
    else
        core=Int[]
        if isempty(selected) && isempty(unknown) && !isempty(active)
            columns,binding=A.goal_columns(rows)
            failures=[count(c->c[i]==1,columns) for i in eachindex(rows)]
            for k in reverse(eachindex(columns))
                if any(i->columns[k][i]==1 && failures[i]==1,active)
                    push!(core,findfirst(==(k),binding))
                else
                    for i in active
                        failures[i]-=columns[k][i]==1
                    end
                end
            end
            sort!(core)
        end
    end
    if !isempty(core)
        all(i->any(j->rows[i][j]==-1,core),active) &&
            all(k->any(i->all(j->j==k || rows[i][j]!=-1,core),active),core) ||
            error("non-minimal obstruction")
    end
    (;selected,unknown,core)
end

"""Pull back a conjunction through actual successor rows.

Each alternative is a *joint* observation. Never construct a new successor
from unrelated member projections. Unmeasured alternatives remain open even
if all known rows meet the target. Nothing here conveys action permission.
"""
function preimage(access,successors,target;covered=trues(length(access)),memo=Dict{Vector{Vector{Int}},NamedTuple}())
    length(access)==length(successors)==length(covered) && !isempty(target) &&
        all(x->x isa Bool,access) && all(x->x isa Bool,covered) || throw(ArgumentError("invalid goal domain"))
    owner=Int[]
    rows=Vector{Int}[]
    unknown=Int[]
    for (i,alternatives) in pairs(successors)
        access[i] || continue
        if !covered[i] || isempty(alternatives)
            push!(unknown,i)
        end
        for a in alternatives
            length(a)==length(target) || throw(ArgumentError("incomplete successor type"))
            push!(rows,Int[isnothing(x) ? 0 : x==t ? 1 : -1 for (x,t) in zip(a,target)])
            push!(owner,i)
        end
    end
    answer=isempty(rows) ? (;selected=Int[],unknown=Int[],core=Int[]) : joint(trues(length(rows)),rows,memo)
    possible=unique(owner[answer.selected])
    union!(unknown,owner[answer.unknown])
    sort!(unknown)
    all_hits=trues(length(access))
    for (i,r) in pairs(rows)
        all_hits[owner[i]] &= all(==(1),r)
    end
    universal=setdiff(filter(i->all_hits[i],possible),unknown)
    negative=setdiff(findall(identity,access),possible,unknown)
    conflict=isempty(unknown) ? answer.core : Int[]
    (;possible,universal,negative,unknown,conflict)
end

# Minimise loss once per *decision*, not per correlated question. A row is
# an independent hypothesis in the caller's joint observation partition.
function information(answers,losses;weights=nothing)
    n=length(losses)
    n>0 && n==length(answers) && !isempty(first(losses)) &&
        all(row->length(row)==length(first(losses)) && all(isfinite,row),losses) ||
        throw(ArgumentError("invalid risk matrix"))
    if !isnothing(weights)
        length(weights)==n && all(w->w isa Real && !(w isa Bool) && isfinite(w) && w>0,weights) &&
            isfinite(sum(weights)) || throw(ArgumentError("invalid probability basis"))
    end
    codes=N.labels(answers)
    grouped=[Int[] for _ in 1:maximum(codes)]
    for i in eachindex(codes)
        push!(grouped[codes[i]],i)
    end
    if !isnothing(N.CHANNEL[])
        proof=N.projection(ones(Int,n),codes,ones(Int,n))
        proof.classes==length(grouped) && N.labels(proof.representative)==codes ||
            error("different observation classes")
    end
    groups=length(grouped)
    minimisers(row)=findall(==(minimum(row)),row)
    if isnothing(weights)
        choices=map(grouped) do g
            common=minimisers(losses[first(g)])
            for j in Iterators.drop(g,1)
                intersect!(common,minimisers(losses[j]))
            end
            common
        end
        changes=all(!isempty,choices) && isempty(reduce(intersect,choices))
        return (;groups,changes,before=nothing,after=nothing,gain=nothing)
    end
    risk(g)=minimum(sum(weights[i]*losses[i][j] for i in g) for j in eachindex(first(losses)))
    before=risk(eachindex(losses))/sum(weights)
    after=sum(risk(g) for g in grouped)/sum(weights)
    gain=max(0.0,before-after)
    (;groups,changes=gain>0,before,after,gain)
end

include("GeneratedExperiments.jl")
include("GeneratedUtility.jl")
include("GeneratedHandoffs.jl")
include("GeneratedOutcomes.jl")
include("GeneratedPurposes.jl")
include("GeneratedConditional.jl")
include("GeneratedWaiting.jl")
include("GeneratedSettlement.jl")
include("GeneratedRouteAudit.jl")
end

const GeneratedRouteJournal=GeneratedRoutes.GeneratedRouteJournal
