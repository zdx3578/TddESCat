# A scoped observer, enabled only during ingestion of a confirmed action.
# It records inputs to the existing lower solver. No solver or checker can
# acquire a reference to the recorder or modify a receipt through it.
const DISCOVERY_TRACES=Base.ScopedValues.ScopedValue{Union{Nothing,Dict{Symbol,NamedTuple}}}(nothing)

function capture_cover_trace!(build,family,proof;reads=())
    traces=DISCOVERY_TRACES[]
    (isnothing(traces) || haskey(traces,family) || proof.status!=:covered ||
        length(proof.selected)<2 || length(proof.requirements)>64) && return
    pairs=build()
    (isnothing(pairs) || isempty(pairs) || length(first(pairs))>64) && return
    all(row->all(pair->all(x->x isa Union{Integer,AbstractString},pair),row),pairs) || return
    traces[family]=(;family=string(family),pairs,proof,reads=sort!(unique(String[r for r in reads if r isa AbstractString])))
end

method_owner(family)="discovery-source/"*string(family)

function publish_discovery_traces!(index,traces,event)
    sources=NamedTuple[]
    for family in sort!(collect(keys(traces)))
        trace=traces[family]
        id=method_owner(family)
        # Two traces from the same receipt cannot teach each other. Allow
        # a later use to replace one of them, keeping independent pairs stable.
        other=method_owner(family==:numeric_guard ? :count_decoder : :numeric_guard)
        if haskey(index.owners,id) && id ∉ index.invalid
            (!haskey(index.owners,other) || other in index.invalid ||
                isdisjoint(index.owners[id].reads,index.owners[other].reads) ||
                !isdisjoint([event;trace.reads],index.owners[other].reads)) && continue
        end
        material=(;event,trace...)
        definition=response_digest(material)
        register_consumer!(index,id,(;kind=:discovery_source,definition,material);reads=[event;trace.reads])
        push!(sources,(;definition,material))
    end
    return sources
end

function available_discovery_sources(index,excluded;groups=nothing)
    result=NamedTuple[]
    blocked=collect(String,excluded)
    for family in (:numeric_guard,:count_decoder)
        id=method_owner(family)
        row=get(index.owners,id,nothing)
        (isnothing(row) || id in index.invalid ||
            any(ref->!outside_confirmation_sources(groups,ref,blocked),row.reads)) && continue
        source=row.origin.material
        response_digest(source)==row.origin.definition || error("Discovery source changed after publication")
        push!(result,source)
        append!(blocked,row.reads)
    end
    return result
end

reduce_answers(mode,answers)=mode==:all ? all(answers) : any(answers)
compare_ports(op,x,y)=op==:different ? !isequal(x,y) : isequal(x,y)

# Learn quantifier order, polarity and port sharing from successful calls
# AND their deletion counterexamples. Never infer a negative from an absent row.
function explains_cover(program,trace)
    (;proof,pairs)=trace
    proof.status==:covered && length(proof.selected)>1 || return false
    length(proof.requirements)==length(pairs)>0 || return false
    width=length(first(pairs))
    all(r->length(r)==width,pairs) || return false
    rows=[findall(p->compare_ports(program.op,p...),row) for row in pairs]
    rows==[r.columns for r in proof.requirements] || return false
    check(columns)=reduce_answers(program.outer,
        (reduce_answers(program.inner,(j in row for j in columns)) for row in rows))
    all(j->1<=j<=width,proof.selected) && check(proof.selected) || return false
    sort(getproperty.(proof.deletion,:column))==sort(proof.selected) || return false
    return all(proof.deletion) do d
        !check(filter(!=(d.column),proof.selected)) &&
            any(r->r.source==d.source && intersect(r.columns,proof.selected)==[d.column],proof.requirements)
    end
end

function solver_template(t)
    requirements=t.proof.requirements
    return (;source=response_digest(t),clauses=[r.columns for r in requirements],t.proof.selected,
        deletion=[(;d.column,row=findfirst(r->r.source==d.source &&
            intersect(r.columns,t.proof.selected)==[d.column],requirements)) for d in t.proof.deletion])
end

# Keep a replayable lower solution separate from the problem conversion.
# Rebinding is conditional on identical ordered clauses and fresh private
# witnesses. Never copy the old evidence identifiers into the new proof.
function reuse_cover_template(templates,clauses,sources)
    for t in templates
        t.clauses==clauses && all(row->!isdisjoint(t.selected,row),clauses) || continue
        [d.column for d in t.deletion]==t.selected && all(d->d.row isa Int &&
            1<=d.row<=length(clauses) && intersect(clauses[d.row],t.selected)==[d.column],t.deletion) || continue
        requirements=[(;source,columns) for (source,columns) in zip(sources,clauses)]
        deletion=[(;d.column,source=sources[d.row]) for d in t.deletion]
        return (;source=t.source,cover=(;status=:covered,selected=copy(t.selected),requirements,
                                       deletion,unresolved=eltype(sources)[]))
    end
    return nothing
end

function discover_cover_method(traces)
    missing=(;status=:insufficient_sources,programs=NamedTuple[])
    length(Set(t.family for t in traces))>=2 && length(Set(t.event for t in traces))>=2 || return missing
    sources=sort!(unique(response_digest.(traces)))
    programs=NamedTuple[]
    for op in (:equal,:different), outer in (:any,:all), inner in (:all,:any)
        sample=(;op,outer,inner)
        all(t->explains_cover(sample,t),traces) && push!(programs,sample)
    end
    # Only this quantifier form can be lowered to the existing cover solver.
    # Retain other compatible descriptions as unresolved alternatives.
    usable=filter(p->p.outer==:all && p.inner==:any,programs)
    isempty(usable) && return (;status=:no_verified_lowering,programs,sources)
    method=(;version=1,programs=usable,sources)
    return (;status=:generated,programs,method,definition=response_digest(method),lower=solver_template.(traces))
end

# Discover candidate port paths from the supplied raw values, including
# nested record fields. A missing field is not an empty collection.
function integer_ports(value;collection=false)
    paths=Tuple[]
    function inspect(v,path)
        if v isa Union{NamedTuple,AbstractDict}
            for k in sort!(collect(keys(v));by=string)
                inspect(v[k],(path...,k))
            end
        elseif collection ? v isa AbstractVector && all(strict_integer,v) : strict_integer(v)
            push!(paths,path)
        end
    end
    inspect(value,())
    return paths
end

read_method_port(row,path)=foldl(getindex,path;init=row)

"""Synthesize a problem conversion from raw records. The independent
checker sees a finished proposal and returns only a Boolean. It supplies
no matrix, program, accepted branch or expected result to the generator."""
function generate_cover_program(check,learned,columns,rows,sources;max_work=10000,lower=(),reverse_order=false)
    learned.status==:generated || return (;status=:no_method)
    response_digest(learned.method)==learned.definition || return (;status=:withdrawn)
    !isempty(rows) && !isempty(columns) || return (;status=:empty_domain)
    length(rows)==length(sources) || throw(DimensionMismatch("One source per row"))
    left=reduce(intersect,integer_ports.(columns))
    right=reduce(intersect,integer_ports.(rows;collection=true))
    paths=NamedTuple[]
    evaluated=Dict{Tuple,NamedTuple}()
    work=DiscoveryWork(max_work)
    finish(status;solution=nothing)=(;status,solution,paths,
        executions=count(r->isnothing(r.source),values(evaluated)),work=work.used)
    folds=reverse_order ? (:all,:any) : (:any,:all)
    for base in learned.method.programs, a in left, b in right, quantifier in folds
        losses=Vector{Int}[]
        for row in rows
            choices=Int[]
            ys=read_method_port(row,b)
            for (i,column) in enumerate(columns)
                discovery_step!(work) || return finish(:work_limit)
                x=read_method_port(column,a)
                reduce_answers(quantifier,(compare_ports(base.op,x,y) for y in ys)) && push!(choices,i)
            end
            push!(losses,choices)
        end
        key=Tuple(Tuple(row) for row in losses)
        for recovery in (:strategy,:requirement)
            program=(;base...,left=string.(a),right=string.(b),quantifier,recovery)
            reused=haskey(evaluated,key)
            result=get!(evaluated,key) do
                rebound=reuse_cover_template(lower,losses,sources)
                isnothing(rebound) ? (;source=nothing,cover=minimal_distinction_cover(losses;sources)) : rebound
            end
            candidate=(;program,result.cover)
            accepted=check(candidate)===true
            push!(paths,(;program,reused,result.source,accepted))
            accepted && return finish(:verified;solution=candidate)
        end
    end
    return finish(isempty(paths) ? :missing_ports : :unresolved)
end

# Replay on the unsimplified task. A hitting set excludes OLD strategies.
# It is only a new requirement. The controller must still solve that task.
function check_preservation_program(candidate,needs,strategies)
    (;program,cover)=candidate
    program.recovery==:requirement && program.outer==:all && program.inner==:any &&
        program.left==("action","id") && program.right==("menu",) &&
        program.quantifier==:all && program.op==:different || return false
    length(strategies)==length(cover.requirements) || return false
    for (row,s) in zip(cover.requirements,strategies)
        row.source==s.event || return false
        for (j,need) in pairs(needs)
            (j in row.columns)==(need.action["id"] ∉ s.menu) || return false
        end
    end
    if cover.status==:unseparated
        return any(s->all(n->n.action["id"] in s.menu,needs),strategies)
    end
    cover.status==:covered && all(s->any(j->needs[j].action["id"] ∉ s.menu,cover.selected),strategies) ||
        return false
    getproperty.(cover.deletion,:column)==cover.selected || return false
    return all(cover.deletion) do d
        any(s->s.event==d.source && needs[d.column].action["id"] ∉ s.menu &&
            all(k->k==d.column || needs[k].action["id"] in s.menu,cover.selected),strategies)
    end
end

"""Compare the frozen converter and the lower solver independently. All
arms consume the same raw records. Only the method-only arm feeds diagnosis.
These are computation comparisons, not counterfactual game trajectories."""
function compare_discovery_transfer(learned,needs,strategies;max_work=10000)
    grammar=(;version=1,programs=[(;op,outer=:all,inner=:any) for op in (:equal,:different)],sources=String[])
    cold=(;status=:generated,method=grammar,definition=response_digest(grammar))
    results=NamedTuple[]
    primary=nothing
    for (method,lower,reverse_order) in ((false,false,false),(false,true,false),(true,false,false),
                                         (true,true,false),(true,false,true))
        start=time_ns()
        run=generate_cover_program(method ? learned : cold,needs,strategies,[s.event for s in strategies];
                max_work,lower=lower ? learned.lower : (),reverse_order) do candidate
            check_preservation_program(candidate,needs,strategies)
        end
        elapsed_ns=Int(time_ns()-start)
        method && !lower && !reverse_order && (primary=run)
        chosen=isnothing(run.solution) ? nothing : run.solution.program
        transfer=unique([p.source for p in run.paths if !isnothing(p.source)])
        push!(results,(;method,lower,reverse_order,run.status,run.work,run.executions,
            attempts=length(run.paths),transfer,chosen,elapsed_ns))
    end
    return (;primary,results)
end

function discover_preservation(learned,needs,strategies)
    fallback()=preservation_problem(needs,strategies)
    if learned.status!=:generated || isempty(needs) || isempty(strategies) || any(s->isnothing(s.menu),strategies)
        return (;result=fallback(),audit=(;status=:not_triggered,reason=learned.status))
    end
    comparison=compare_discovery_transfer(learned,needs,strategies)
    proof=comparison.primary
    audit=(;learned.definition,learned.method,proof.status,proof.paths,proof.executions,proof.work,
        comparison=comparison.results)
    proof.status==:verified || return (;result=fallback(),audit)
    cover=proof.solution.cover
    result=(;status=cover.status==:covered ? "new_requirement" : "reuse_available",cover)
    return (;result,audit)
end
