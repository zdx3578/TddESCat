# A primitive-positive query over one finite domain. The variables are
# elements of the product, not hypothetical observations of an environment.
function product_query(domain,examples,relations,work)
    n=length(examples)
    power=big(length(domain))^n
    power<=work.remaining || return nothing
    variables=Tuple[]
    for x in Iterators.product(ntuple(_->domain,n)...)
        discovery_step!(work) || return nothing
        push!(variables,x)
    end
    ids=Dict(v=>i for (i,v) in pairs(variables))
    ports=Tuple(ids[Tuple(x[j] for x in examples)] for j in eachindex(first(examples)))
    facts=NamedTuple[]
    for relation in relations
        rows=relation.allowed
        isempty(rows) && continue
        for terms in Iterators.product(ntuple(_->rows,n)...)
            discovery_step!(work) || return nothing
            args=Tuple(ids[Tuple(row[j] for row in terms)] for j in eachindex(first(rows)))
            push!(facts,(;name=relation.name,ports=args))
        end
    end
    return (;variables,ports,facts)
end

function evaluate_product(query,domain,relations,output,work)
    length(output)==length(query.ports) || throw(DimensionMismatch("Wrong query arity"))
    interpretations=Dict(r.name=>r.allowed for r in relations)
    tables=NamedTuple[(;f.ports,allowed=interpretations[f.name]) for f in query.facts]
    append!(tables,[(;ports=(p,),allowed=[(x,)]) for (p,x) in zip(query.ports,output)])
    return section_assignment(fill(domain,length(query.variables)),tables,work)
end

"""Exact finite synthesis of a disjunction of primitive-positive queries.
Only labelled negatives are excluded. Return the non-dominated costs of
additional public relations and branch count, with counterexample maps."""
function discover_branches(domain,positives,negatives,language;extensions=(),max_work=100000)
    work=DiscoveryWork(max_work)
    frontier=NamedTuple[]
    conflicts=NamedTuple[]
    finish(status)=(;status,frontier,conflicts,work=work.used)
    (isempty(domain) || isempty(positives)) && return finish(:empty_domain)
    any(unresolved_mapping_value,domain) && return finish(:incomplete)
    rows=[collect(positives);collect(negatives)]
    arity=length(first(positives))
    all(r->length(r)==arity && all(in(domain),r),rows) || throw(ArgumentError("Invalid labelled tuple"))
    any(r->!get(r,:complete,true),language) && return finish(:incomplete)
    optional=[r for r in extensions if get(r,:readable,false) && get(r,:updatable,false) && get(r,:complete,false)]
    all(r->strict_integer(r.cost) && r.cost>=0,optional) || throw(ArgumentError("Invalid relation cost"))
    catalog=[collect(language);optional]
    allunique(r.name for r in catalog) && allunique(domain) || throw(ArgumentError("Repeated relation or element"))
    for r in catalog
        all(row->length(row)==length(first(r.allowed)) && all(in(domain),row),r.allowed) ||
            throw(ArgumentError("Invalid relation interpretation"))
    end
    # A fixed homomorphism is destroyed only if a new product fact has an
    # image outside the same relation. Re-test after extending the language.
    function breakers(group,assignment,selected)
        hits=Int[]
        for (i,r) in pairs(optional)
            i in selected && continue
            query=product_query(domain,positives[group],(r,),work)
            isnothing(query) && return nothing
            if any(f->!any(row->all(j->isequal(row[j],assignment[f.ports[j]]),eachindex(row)),r.allowed),query.facts)
                push!(hits,i)
            end
        end
        return hits
    end
    cache=Dict{Tuple,NamedTuple}()
    function probe(group,selected,relations)
        return get!(cache,(Tuple(group),Tuple(selected))) do
            query=product_query(domain,positives[group],relations,work)
            isnothing(query) && return (;status=:work_limit)
            for y in negatives
                answer=evaluate_product(query,domain,relations,y,work)
                answer===:work_limit && return (;status=:work_limit)
                answer===:conflict || return (;status=:conflict,query,negative=y,assignment=answer)
            end
            # Each component projection must satisfy the original atoms
            # and the designated output ports, including repeated variables.
            byname=Dict(r.name=>Set(Tuple.(r.allowed)) for r in relations)
            for (i,p) in pairs(group)
                projection=[v[i] for v in query.variables]
                Tuple(projection[j] for j in query.ports)==Tuple(positives[p]) &&
                    all(f->Tuple(projection[j] for j in f.ports) in byname[f.name],query.facts) ||
                    error("Canonical branch failed to recover its generating tuple")
            end
            return (;status=:solved,query)
        end
    end
    function partition(selected,relations,bound)
        groups=Vector{Int}[]
        function color(i)
            discovery_step!(work) || return :work_limit
            if i>length(positives)
                return [(;examples=copy(g),probe(g,selected,relations).query) for g in groups]
            end
            for k in 1:min(length(groups)+1,bound)
                fresh=k>length(groups)
                fresh && push!(groups,Int[])
                group=groups[k]
                push!(group,i)
                cut=any(c->issubset(c.group,group) && isdisjoint(selected,c.breakers),conflicts)
                if !cut
                    found=probe(group,selected,relations)
                    found.status==:work_limit && return :work_limit
                    if found.status==:solved
                        answer=color(i+1)
                        isnothing(answer) || return answer
                    else
                        core=copy(group)
                        for j in group
                            length(core)==1 && break
                            reduced=filter(!=(j),core)
                            trial=probe(reduced,selected,relations)
                            trial.status==:work_limit && return :work_limit
                            if trial.status==:conflict
                                core,found=reduced,trial
                            end
                        end
                        hits=breakers(core,found.assignment,selected)
                        isnothing(hits) && return :work_limit
                        push!(conflicts,(;group=core,selected=copy(selected),found.negative,
                            found.assignment,found.query,breakers=hits))
                    end
                end
                pop!(group)
                fresh && pop!(groups)
            end
            return nothing
        end
        return color(1)
    end
    function choose(selected,start,cost)
        discovery_step!(work) || return false
        relations=[collect(language);optional[selected]]
        for bound in 1:length(positives)
            any(p->p.cost<=cost && length(p.branches)<=bound,frontier) && break
            answer=partition(selected,relations,bound)
            answer===:work_limit && return false
            isnothing(answer) && continue
            filter!(p->p.cost<cost || length(p.branches)<length(answer),frontier)
            push!(frontier,(;cost,selected=copy(selected),relations=[r.name for r in relations],branches=answer))
            break
        end
        any(p->p.cost<=cost && length(p.branches)==1,frontier) && return true
        for j in start:length(optional)
            choose([selected;j],j+1,cost+optional[j].cost) || return false
        end
        return true
    end
    choose(Int[],1,big(0)) || return finish(:work_limit)
    return finish(isempty(frontier) ? :no_program_in_scope : :solved)
end
