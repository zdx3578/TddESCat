# Derive a finite projection from the successful readers of two independent
# lower problems. This analysis produces no command, permission or causal fact.
# The role operators all return a record, never an integer event identifier.
function role_cover_operators()
    return Dict(name=>Dict("inputs"=>String[],"output"=>"record")
        for name in ("anchor","left","right","representative"))
end

function role_comparison(call)
    call["operator"]=="all" || return nothing
    inner=only(call["args"])
    inner["operator"]=="any" || return nothing
    comparison=only(inner["args"])
    comparison["operator"]=="different" || return nothing
    left,right=comparison["args"]
    return (;op=Symbol(comparison["operator"]),left=Symbol(left["operator"]),right=Symbol(right["operator"]))
end

function role_cover_source(t,program)
    hasproperty(t,:receipt) && !isempty(t.pairs) || return nothing
    rows=t.proof.requirements
    proof=minimal_distinction_cover([r.columns for r in rows];sources=[r.source for r in rows])
    proof==t.proof || return nothing
    left=if t.family=="numeric_guard"
        anchor=get(t.receipt,:anchor,nothing)
        positive_integer(anchor) && all(r->positive_integer(r.source) && r.source!=anchor,rows) || return nothing
        all(x->first.(x)==first.(first(t.pairs)),t.pairs) || return nothing
        "anchor"
    elseif t.family=="count_decoder"
        all(r->r.source isa Tuple && length(r.source)==2 && all(positive_integer,r.source) &&
            first(r.source)<last(r.source),rows) || return nothing
        "left"
    else
        return nothing
    end
    # Lower only verified calls. A repeated left record and a row-pair
    # reference have the same result type, but different access programs.
    compare=wire_call(string(program.op),[wire_call(left,Any[]),wire_call("right",Any[])])
    call=wire_call(string(program.outer),[wire_call(string(program.inner),[compare])])
    rule=role_comparison(call)
    isnothing(rule) && return nothing
    records=Dict{Int,Vector{Int}}()
    for (pair,requirement) in zip(t.pairs,rows)
        all(x->all(strict_integer,x),pair) || return nothing
        i,j=rule.left==:anchor ? (t.receipt.anchor,requirement.source) : requirement.source
        for (index,record) in ((i,first.(pair)),(j,last.(pair)))
            get!(records,index,record)==record || return nothing
        end
        cols=findall(k->compare_ports(rule.op,records[i][k],records[j][k]),eachindex(pair))
        cols==requirement.columns || return nothing
    end
    return call
end

function derive_role_cover(traces,groups;withdrawn=())
    length(traces)==2 || return (;status=:insufficient_sources)
    used=Set{String}()
    reads=String[]
    for t in traces
        refs=unique([t.event;t.reads])
        isempty(t.reads) && return (;status=:missing_ancestry)
        ancestors=[confirmation_group(groups,r) for r in refs]
        all(a->a isa String && !isempty(a),ancestors) || return (;status=:missing_ancestry)
        isdisjoint(used,ancestors) || return (;status=:overlap)
        union!(used,ancestors)
        append!(reads,refs)
    end
    isdisjoint(withdrawn,reads) && isdisjoint(withdrawn,used) || return (;status=:withdrawn)
    learned=discover_cover_method(traces)
    learned.status==:generated && length(learned.method.programs)==1 || return (;status=:unproved)
    isdisjoint(withdrawn,learned.method.sources) || return (;status=:withdrawn)
    law=only(learned.method.programs)
    calls=[role_cover_source(t,law) for t in traces]
    any(isnothing,calls) && return (;status=:unproved)
    operators=role_cover_operators()
    unified=anti_unify_construction_calls(calls...,operators,Dict())
    isnothing(unified) && return (;status=:unproved)
    bindings=[unified.lvalues,unified.rvalues]
    all(expand_construction_calls(unified.body,Dict(),operators,nothing,b)==call
        for (b,call) in zip(bindings,calls)) || return (;status=:unproved)
    sort!(unique!(reads))
    method=(;version=1,unified.body,unified.parameters,bindings,calls,
        sources=getproperty.(learned.lower,:source),reads,origins=[groups[r] for r in reads],groups=sort!(collect(used)))
    return (;status=:generated,method,definition=role_digest(method))
end

function bind_role_cover(method)
    # A fresh role chooses the first representative of each current projected
    # key. Earlier witnesses supplied only an anchor or a pre-existing pair.
    operators=role_cover_operators()
    header=("record",)
    spec=Dict("header"=>header,"body"=>method.body,"parameters"=>method.parameters)
    call=construction_method_call("derived",["representative"])
    return expand_construction_calls(call,Dict("derived"=>spec),operators,header)
end

"""Find only the next violated requirement. Each conflicting pair contributes
one exact clause. An empty clause refutes this language on that pair. Never
publish an answer for an incomplete search or an unobserved target."""
function generate_role_cover(learned,cases,groups;withdrawn=(),max_work=10000)
    learned.status==:generated || return (;status=:no_method)
    method=learned.method
    learned.definition==response_digest(method) &&
        isdisjoint(withdrawn,(learned.definition,method.sources...,method.reads...,method.groups...)) ||
        return (;status=:withdrawn)
    all(confirmation_group(groups,r)==g for (r,g) in zip(method.reads,method.origins)) ||
        return (;status=:withdrawn)
    isempty(cases) && return (;status=:no_data)
    reads=sort!(unique([ref for c in cases for ref in (c.event,c.before)]))
    ancestors=[confirmation_group(groups,r) for r in reads]
    all(a->a isa String && !isempty(a),ancestors) || return (;status=:missing_ancestry)
    isdisjoint(method.reads,reads) && isdisjoint(method.groups,ancestors) || return (;status=:overlap)
    isdisjoint(withdrawn,reads) && isdisjoint(withdrawn,ancestors) || return (;status=:withdrawn)
    all(c->!isnothing(c.answer) && !isnothing(c.context),cases) || return (;status=:missing_value)
    ports=reduce(intersect,[integer_ports(c.inputs) for c in cases])
    isempty(ports) && return (;status=:missing_ports)
    paths=[collect(string.(path)) for path in ports]
    allunique(paths) && all(c->all(p->strict_integer(submitted_port(c.inputs,p)),paths),cases) ||
        return (;status=:ambiguous_ports)
    call=bind_role_cover(method)
    rule=role_comparison(call)
    !isnothing(rule) && rule.left==:representative && rule.right==:right || return (;status=:unproved)
    work=DiscoveryWork(max_work)
    cuts=Vector{Int}[]
    origins=Tuple{Int,Int}[]
    while true
        cover=minimal_distinction_cover(cuts;sources=origins)
        if cover.status!=:unseparated
            selected=paths[cover.selected]
            first_row=Dict{Tuple,Int}()
            collision=nothing
            for (j,c) in pairs(cases)
                discovery_step!(work) || return (;status=:work_limit,work=work.used)
                key=(c.context,Tuple(submitted_port(c.inputs,path) for path in selected))
                i=get!(first_row,key,j)
                if !isequal(cases[i].answer,c.answer)
                    collision=(i,j)
                    break
                end
            end
            if !isnothing(collision)
                i,j=collision
                frame=(;representative=cases[i].inputs,right=cases[j].inputs)
                left,right=getproperty(frame,rule.left),getproperty(frame,rule.right)
                row=Int[]
                for (k,path) in pairs(paths)
                    discovery_step!(work) || return (;status=:work_limit,work=work.used)
                    a,b=submitted_port(left,path),submitted_port(right,path)
                    compare_ports(rule.op,a,b) && push!(row,k)
                end
                push!(cuts,row)
                push!(origins,collision)
                continue
            end
        end
        material=(;method=learned.definition,call,paths,cover,reads,groups=sort!(unique(ancestors)),
            origins=ancestors,input=response_digest(cases))
        return (;status=cover.status,material,definition=response_digest(material),work=work.used)
    end
end

"""Deliver only a value supported by the original cases under the frozen
projection. A consumer supplies the new input without its answer. Recheck
sources at every delivery, even when a numeric answer would be unchanged."""
function read_role_projection(learned,result,cases,query,groups;withdrawn=())
    result.status==:covered && learned.status==:generated || return nothing
    m=result.material
    result.definition==response_digest(m) && m.input==response_digest(cases) &&
        m.method==learned.definition==response_digest(learned.method) &&
        m.call==bind_role_cover(learned.method) || return nothing
    for item in (learned,result)
        a=item===learned ? learned.method : result.material
        item.definition in withdrawn && return nothing
        isdisjoint(a.reads,withdrawn) && isdisjoint(a.groups,withdrawn) &&
            all(confirmation_group(groups,r)==g for (r,g) in zip(a.reads,a.origins)) || return nothing
    end
    isdisjoint(learned.method.sources,withdrawn) || return nothing
    paths=m.paths[m.cover.selected]
    isempty(paths) && return nothing
    keys=[submitted_port(query.inputs,p) for p in paths]
    all(strict_integer,keys) || return nothing
    answer=nothing
    for c in cases
        isequal(c.context,query.context) || continue
        all(isequal(submitted_port(c.inputs,p),v) for (p,v) in zip(paths,keys)) || continue
        isnothing(answer) || isequal(answer,c.answer) || return nothing
        answer=c.answer
    end
    return answer
end
