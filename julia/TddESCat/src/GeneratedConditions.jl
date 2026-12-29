# Build the finite product of *observed* columns. Missing entries restrict
# the domain. A deletion must supply an actual old counterexample, even if
# the order of deleting independent coordinates changes the remaining key.
get_port(g)=(g[1],g[2])
accept(d,c,g)=read_now(d,c,get_port(g))==last(g)
accepts(d,c,path)=all(g->accept(d,c,g),path)
observed(d,row,g)=column(d,get_port(g))[row]==last(g)

function deletion_proof(d,answers,query,reverse_order)
    path=query.path
    kept=collect(eachindex(path))
    dissent=findall(!=(query.value),answers)
    hit(j)=findfirst(i->all(k->k==j || observed(d,i,path[k]),kept),dissent)
    for j in (reverse_order ? reverse(eachindex(path)) : eachindex(path))
        isnothing(hit(j)) && filter!(!=(j),kept)
    end
    isnothing(hit(0)) || error("Reduced read admits a conflicting historical output")
    witnesses=[(k,dissent[hit(k)]) for k in kept]
    (;kept,witnesses)
end

# The solver works on the irredundant bad fibers of a single current query.
# Materialize only guards which can leave at least one actual support row.
# Equivalent cuts retain their port alternatives and a fresh input must be
# rebound before assuming they are still equivalent.
function joint_conditions(d,c,answers,q)
    bad=findall(!=(q.value),answers)
    isempty(bad) && return (;status="complete",guards=Guard[],aliases=Vector{Guard}[],
        keys=[Int[]],witnesses=[Point[]],cursor=nothing,rows=Int[],missing=Int[])
    guards=Guard[]
    aliases=Vector{Guard}[]
    groups=Dict{BitSet,Int}()
    seen=Set{Port}()
    for port in Iterators.flatten((get_port.(q.path),Iterators.flatten(s.alternatives for s in q.steps)))
        port in seen && continue
        push!(seen,port)
        value=read_now(d,c,port)
        value==OMIT && continue
        col=column(d,port)
        all(i->col[i]==value,q.active) || continue
        different=BitSet(i for i in bad if col[i]!=value)
        isempty(different) && continue
        g=(port...,value)
        id=get!(groups,different) do
            push!(guards,g)
            push!(aliases,Guard[])
            length(guards)
        end
        push!(aliases[id],g)
    end
    # Minimal transversals of the disagreement hypergraph. Keep the source
    # row even when several observations impose the same obstruction.
    rows=Int[]
    conflicts=Vector{Int}[]
    missing=Int[]
    for i in bad
        edges=findall(g->!observed(d,i,g),guards)
        isempty(edges) && error("No separable bad fiber")
        any(g->column(d,get_port(g))[i]==OMIT,guards) && push!(missing,i)
        any(e->issubset(e,edges),conflicts) && continue
        supersets=findall(e->issubset(edges,e),conflicts)
        deleteat!(conflicts,supersets)
        deleteat!(rows,supersets)
        push!(conflicts,edges)
        push!(rows,i)
    end
    columns=[Int[1;[Int(j ∉ edge) for edge in conflicts]] for j in eachindex(guards)]
    proof=get!(d.cuts,columns) do
        choices=[Set([1]);[Set([0]) for _ in rows]]
        joint_reads(columns,choices,string.(eachindex(choices));limit=1024)
    end
    proof.status in ("complete","limited") || error("Native solver lost a successful read")
    witnesses=Vector{Point}[]
    for key in proof.minimal
        all(e->!isdisjoint(e,key),conflicts) || error("Incomplete native condition cover")
        checks=Point[]
        for k in key
            row=findfirst(i->all(j->j==k || observed(d,i,guards[j]),key),bad)
            !isnothing(row) && !observed(d,bad[row],guards[k]) || error("No actual deletion witness")
            push!(checks,(k,bad[row]))
        end
        push!(witnesses,checks)
    end
    (;proof.status,guards,aliases,keys=proof.minimal,witnesses,proof.cursor,rows,missing)
end

# A factor is defined only on measured joint values. The map and each side
# of a failure point back to the same ordered observation list.
function factor_read(fine,coarse)
    length(fine)==length(coarse) || throw(DimensionMismatch("Unaligned readers"))
    firsts=Dict{Int,Int}()
    image=Point[]
    missing=Int[]
    for i in eachindex(fine)
        if fine[i]==OMIT || coarse[i]==OMIT
            push!(missing,i)
            continue
        end
        j=get!(firsts,fine[i],i)
        coarse[i]==coarse[j] || return (;status="conflict",witness=(j,i),image,missing)
        j==i && push!(image,(fine[i],coarse[i]))
    end
    status=isempty(image) || !isempty(missing) ? "partial" : "factor"
    (;status,witness=nothing,image,missing)
end

function recovery_order(d,paths)
    ports=sort!(unique!(Port[get_port(g) for path in paths for g in path]))
    edges=NamedTuple[]
    for (i,p) in pairs(ports), j in 1:i-1
        a,b=column(d,p),column(d,ports[j])
        forward=factor_read(a,b)
        reverse=factor_read(b,a)
        push!(edges,(;fine=i,coarse=j,forward,reverse))
    end
    (;ports,edges)
end

function nodes(d,c,block,q)
    ids=String[]
    repairs=NamedTuple[]
    old=Port[]
    for s in q.steps
        isnothing(s.port) && break
        a,b=d.samples[s.i],d.samples[s.j]
        added=s.port
        lag=first(added)
        examples=(s.i,s.j)
        conflict=(a.event,b.event)
        sources=unique!(String[a.before,a.event,b.before,b.event])
        for p in (old...,added), j in examples
            start=j-first(p)
            append!(sources,(d.samples[k].before for k in start:j-1))
        end
        unique!(sources)
        members=point.(size(d.frame,2),block.sites)
        values=(read_at(d,s.i,added),read_at(d,s.j,added))
        answers=(ends(block.answers[s.i]),ends(block.answers[s.j]))
        # The definition includes the first conflict, its existing chain
        # and the refinement. It excludes future support counts and labels.
        id="generated-read/"*semantic_hash((conflict,members,old,added,values,answers))
        push!(repairs,(;id,conflict,members,phase=0,commands=(a.command,b.command),
            answers,old=copy(old),added,values,sources,total=s.total,removed=s.removed))
        push!(ids,id)
        push!(old,added)
    end
    (;ids,repairs)
end

required_id(sites,phase,prior,value)=semantic_hash((sites,phase,prior,value))
function effect_row(d,sites,phase,prior,value,path,readings)
    width=size(d.frame,2)
    members=point.(width,sites)
    guards=Guard[(point(width,k)...,v) for (lag,k,v) in path if lag==0 && k>0]
    evidence=[(;value=v,sources=sort!(unique!(events))) for (v,events) in sort!(collect(readings);by=first)]
    rivals=Int[r.value for r in evidence if r.value!=value]
    sources=sort!(unique!(String[e for r in evidence for e in r.sources]))
    id=required_id(sites,phase,prior,value)
    (;id,members,phase,prior,value,rivals,sources,guards,evidence)
end

function offer_rows(d,c)
    out=NamedTuple[]
    prior=findlast(s->s.command==c,d.samples)
    for b in d.groups
        all(iszero,b.answers) && continue
        current=ink(d.frame,first(b.sites))
        all(i->ink(d.frame,i)==current,b.sites) || error("Unaligned history group")
        q=query(d,c,b.answers)
        readings=Dict{Int,Vector{String}}()
        function add(rows)
            for i in rows
                t=b.answers[i]
                t==0 || t÷256==current || continue
                push!(get!(Vector{String},readings,paint(t,current)),d.samples[i].event)
            end
        end
        if q.status in ("known","inseparable")
            add(q.active)
        end
        main=q.status=="known" && !isempty(readings) ? only(keys(readings)) : nothing
        recent=query(d,c,b.answers;reference=true)
        recent.status=="known" && add(recent.active)
        isnothing(prior) || add((prior,))
        isempty(readings) && continue
        value=isnothing(main) ? minimum(keys(readings)) : main
        value==current && length(readings)==1 && continue
        push!(out,effect_row(d,b.sites,0,current,value,q.path,readings))
    end
    append!(out,phase_rows(d,c))
    out
end

# Learn an ordered word only when an endpoint has already hidden an
# intermediate change. The word is an output, never a current input.
function phase_rows(d,c)
    out=NamedTuple[]
    for b in d.paths
        any(t->t>0 && length(d.words[t])>1,b.answers) || continue
        q=query(d,c,b.answers)
        q.status=="known" && q.value>0 || continue
        path=d.words[q.value]
        initial=first(path)[2]
        all(i->ink(d.frame,i)==initial,b.sites) || continue
        for (phase,_,value) in path
            value==last(path)[3] && continue
            events=String[d.samples[i].event for i in q.active]
            push!(out,effect_row(d,b.sites,phase,initial,value,q.path,Dict(value=>events)))
        end
    end
    out
end

function verify_prefix(d,obs,before)
    before==d.before && last(obs.frames)==d.frame && obs.state=="NOT_FINISHED" ||
        error("Generated reader prefix no longer visible")
end

function forecasts(d,obs,before,commands)
    verify_prefix(d,obs,before)
    reads=source_ids(d)
    rows=NamedTuple[]
    # Unseen complete commands have exactly the same matches in the old
    # table. Reuse the computation without identifying the commands.
    seen=Set(s.command for s in d.samples)
    unknown=nothing
    for c in unique(collect(commands))
        legal(c) && first(c) in obs.available_actions || continue
        if c in seen
            effects=offer_rows(d,c)
        else
            isnothing(unknown) && (unknown=offer_rows(d,c))
            effects=unknown
        end
        push!(rows,(;command=c,before,reads,effects))
    end
    rows
end

# An unmet input to an observed edit, not a request to change an arbitrary
# pixel. A prefix-local preimage has no authority to send a command.
function requirements(d,obs,before)
    verify_prefix(d,obs,before)
    results=Dict{Command,Vector{NamedTuple}}()
    reads=source_ids(d)
    width=size(d.frame,2)
    for b in d.groups
        by_effect=Dict{Tuple{Command,Int},Vector{String}}()
        for (i,t) in pairs(b.answers)
            t==0 && continue
            a=d.samples[i]
            first(a.command) in obs.available_actions || continue
            push!(get!(Vector{String},by_effect,(a.command,t)),a.event)
        end
        for ((c,t),events) in sort!(collect(by_effect);by=first)
            prior,value=ends(t)
            missing=Guard[(point(width,i)...,prior) for i in b.sites if ink(d.frame,i)!=prior]
            isempty(missing) && continue
            effect=effect_row(d,b.sites,0,prior,value,Guard[],Dict(value=>events))
            push!(get!(Vector{NamedTuple},results,c),merge(effect,(;guards=missing)))
        end
    end
    [(;command=c,before,reads,effects) for (c,effects) in sort!(collect(results);by=first)]
end
