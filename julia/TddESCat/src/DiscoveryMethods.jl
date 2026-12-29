# A scoped observer, enabled only during ingestion of a confirmed action.
# It records inputs to the existing lower solver. No solver or checker can
# acquire a reference to the recorder or modify a receipt through it.
const DISCOVERY_TRACES=Base.ScopedValues.ScopedValue{Union{Nothing,Dict{Symbol,NamedTuple}}}(nothing)

# Two additional lower tasks on a confirmed, ordered edit relation. The
# guard is conditional on membership in the changed pixels of this phase.
# Neither it nor an injective count key predicts which pixels will change.
function receipt_cover_traces!(traces,pattern;request=nothing)
    (isnothing(pattern) || pattern.boundary!=:continuous || isnothing(pattern.before)) && return
    reads=[pattern.before]
    for (phase,w) in pairs(pattern.windows)
        w.alignment==:aligned && w.before_size==w.after_size || return
        2<=length(w.edits)÷4<=64 || continue
        edits=w.edits
        rows=NTuple{4,Int}[(edits[i],edits[i+1],edits[i+2],edits[i+3]) for i in 1:4:length(edits)]
        if !haskey(traces,:count_decoder)
            # Can the distinct position count in *each* transition group
            # be reconstructed using fewer coordinates?
            result=Base.ScopedValues.with(DISCOVERY_TRACES=>nothing) do
                receipt_count_plan!(request,phase,rows)
            end
            if !isnothing(result) && length(result.proof.selected)>1
                proof=result.proof
                values=[[(rows[a][j],rows[b][j]) for j in 1:2] for r in proof.requirements for (a,b) in (r.source,)]
                receipt=(;phase)
                if !isnothing(request) && !isempty(request.deliveries) && last(request.deliveries).phase==phase
                    receipt=merge(receipt,(;role_cover=last(request.deliveries).definition))
                end
                traces[:count_decoder]=(;family="count_decoder",pairs=values,proof,reads,receipt)
            end
        end
        if !haskey(traces,:numeric_guard)
            features(r)=ReceiptPoint(r[1],r[2])
            for (anchor,r) in pairs(rows)
                negative=findall(p->p[3]==r[3] && p[4]!=r[4],rows)
                isempty(negative) && continue
                if !isnothing(request) && !isnothing(get(request,:guard,nothing))
                    solved=receipt_singleton!(request,r,rows,negative)
                    if !isnothing(solved)
                        receipt_guard_trace!(traces,rows,anchor,r,negative,solved,reads,phase)
                        break
                    end
                end
                guards=Base.ScopedValues.with(DISCOVERY_TRACES=>nothing) do
                    numeric_guard_distinctions(Dict("x"=>r[1],"y"=>r[2]),
                        [features(rows[j]) for j in negative],negative)
                end
                isempty(guards) && continue
                receipt_guard_trace!(traces,rows,anchor,r,negative,first(guards),reads,phase)
                break
            end
        end
        haskey(traces,:numeric_guard) && haskey(traces,:count_decoder) && break
    end
end

function receipt_guard_trace!(traces,rows,anchor,r,negative,g,reads,phase)
    features(r)=ReceiptPoint(r[1],r[2])
    fields=first.(g.literals)
    values=[[(v,features(rows[j])[k]) for (k,v) in g.literals] for j in negative]
    proof=merge(g.cover,(;status=:covered))
    # Reconstruct the original implication over the entire
    # changed-cell domain, not just the negative examples.
    all(p->p[3]!=r[3] || p[4]==r[4] || any(i->begin
        k,v=g.literals[i]
        features(p)[k]!=v
    end,proof.selected),rows) || error("Invalid receipt guard")
    traces[:numeric_guard]=(;family="numeric_guard",pairs=values,proof,reads,
        receipt=(;phase,anchor,fields))
    return
end

function capture_cover_trace!(build,family,proof;reads=())
    traces=DISCOVERY_TRACES[]
    (isnothing(traces) || haskey(traces,family) || proof.status!=:covered ||
        length(proof.selected)<2 || length(proof.requirements)>64) && return
    pairs=build()
    (isnothing(pairs) || isempty(pairs) || length(first(pairs))>64) && return
    all(row->all(pair->all(x->x isa Union{Integer,AbstractString},pair),row),pairs) || return
    traces[family]=(;family=string(family),pairs,proof,reads=sort!(unique(String[r for r in reads if r isa AbstractString])))
end

method_owner(family,definition)="discovery-source/"*string(family)*"/"*definition

function publish_discovery_traces!(index,traces,event;before=nothing,role_parent=nothing)
    sources=NamedTuple[]
    for family in sort!(collect(keys(traces)))
        publish_discovery_trace!(sources,index,family,traces[family],event,before,role_parent)
    end
    return sources
end

function publish_discovery_trace!(sources,index,family,trace,event,before,role_parent)
    if !isnothing(before)
        trace=merge(trace,(;reads=sort!(unique([before;trace.reads]))))
    end
    material=(;event,trace...)
    definition=hasproperty(trace,:receipt) ? role_digest(material) : response_digest(material)
    id=method_owner(family,definition)
    haskey(index.owners,id) && return
    reads=[event;trace.reads]
    isdisjoint(reads,index.invalid) || return
    origin=(;kind=:discovery_source,definition,material,published=index.generation+1)
    if family==:count_decoder && !isnothing(role_parent)
        ancestry=sort!(unique([reads;role_parent.reads]))
        origin=merge(origin,(;ancestry))
        reads=[ancestry;role_parent.owner]
        isdisjoint(reads,index.invalid) || return
    end
    register_consumer!(index,id,origin;reads)
    push!(sources,(;definition,material))
    return
end

function available_discovery_sources(index,excluded;groups=nothing,role_inputs=false)
    # Choose a pair only after excluding the held-out window and grouping
    # repeated confirmations. A locally oldest source need not admit a mate.
    families=Dict("numeric_guard"=>NamedTuple[],"count_decoder"=>NamedTuple[])
    footprint(refs)=Set(confirmation_group(groups,r) for r in refs)
    blocked=footprint(excluded)
    nothing in blocked && return NamedTuple[]
    for (id,row) in index.owners
        get(row.origin,:kind,nothing)==:discovery_source || continue
        (id in index.invalid || !isdisjoint(row.reads,index.invalid)) && continue
        if role_inputs
            material=row.origin.material
            hasproperty(material,:receipt) && !hasproperty(material.receipt,:role_cover) || continue
        end
        used=footprint(get(row.origin,:ancestry,row.reads))
        (nothing in used || !isdisjoint(used,blocked)) && continue
        push!(families[row.origin.material.family],(;row.origin,used))
    end
    for pool in values(families)
        sort!(pool;by=t->(get(t.origin,:published,0),t.origin.definition))
    end
    function original(t)
        response_digest(t.origin.material)==t.origin.definition || error("Discovery source changed after publication")
        return t.origin.material
    end
    left,right=families["numeric_guard"],families["count_decoder"]
    if !isempty(left) && !isempty(right)
        plan=resolve_capability(calculation_methods(),:source_pair,(:left,:right);requirements=(:source_pair=>SOURCE_PAIR_MEANING,))
        pair=execute_capability(plan,(;left,right))
        isnothing(pair) || return NamedTuple[original(left[pair[1]]),original(right[pair[2]])]
    end
    pool=isempty(left) ? right : left
    return isempty(pool) ? NamedTuple[] : NamedTuple[original(first(pool))]
end

reduce_answers(mode,answers)=mode==:all ? all(answers) : any(answers)
compare_ports(op,x,y)=op==:different ? !isequal(x,y) : isequal(x,y)

# A witnessed pair and its membership in the corresponding clause determine
# the only possible polarity. Check the entire matrix once before sharing it
# across quantifiers. Never use a missing row to infer a negative.
function cover_evidence(trace)
    (;proof,pairs)=trace
    proof.status==:covered && (length(proof.selected)>1 ||
        (trace.family=="numeric_guard" && hasproperty(trace,:receipt) && length(proof.selected)==1)) || return nothing
    length(proof.requirements)==length(pairs)>0 || return nothing
    width=length(first(pairs))
    width>0 && all(j->1<=j<=width,proof.selected) || return nothing
    first_hit=1 in first(proof.requirements).columns
    op=isequal(first(first(pairs))...)==first_hit ? :equal : :different
    for (row,requirement) in zip(pairs,proof.requirements)
        length(row)==width || return nothing
        findall(p->compare_ports(op,p...),row)==requirement.columns || return nothing
    end
    sort(getproperty.(proof.deletion,:column))==sort(proof.selected) || return nothing
    deletion=cover_deletion_rows(proof)
    any(d->isnothing(d.row),deletion) && return nothing
    return (;op,proof,deletion)
end

function cover_deletion_rows(proof)
    return [(;d.column,row=findfirst(r->r.source==d.source &&
        intersect(r.columns,proof.selected)==[d.column],proof.requirements)) for d in proof.deletion]
end

function explains_prepared_cover(program,evidence)
    !isnothing(evidence) && evidence.op==program.op || return false
    proof=evidence.proof
    check(omit)=reduce_answers(program.outer,
        (reduce_answers(program.inner,(j in r.columns for j in proof.selected if j != omit))
         for r in proof.requirements))
    return check(0) && all(d->!check(d.column),proof.deletion)
end

explains_cover(program,trace)=explains_prepared_cover(program,cover_evidence(trace))

function solver_template(t,source=response_digest(t),deletion=cover_deletion_rows(t.proof))
    return (;source,clauses=[r.columns for r in t.proof.requirements],t.proof.selected,deletion)
end

# The row map preserves the full multiset, including repeated obligations.
# A permutation of training rows does not authorize a column permutation.
function cover_transport(t,clauses)
    length(t.clauses)==length(clauses) || return nothing
    positions=Dict{Tuple,Vector{Int}}()
    for i in reverse(eachindex(clauses))
        push!(get!(Vector{Int},positions,Tuple(clauses[i])),i)
    end
    mapping=Int[]
    for row in t.clauses
        ids=get(positions,Tuple(row),nothing)
        (isnothing(ids) || isempty(ids)) && return nothing
        push!(mapping,pop!(ids))
    end
    issorted(t.selected) && allunique(t.selected) && [d.column for d in t.deletion]==t.selected &&
        all(row->!isdisjoint(t.selected,row),clauses) || return nothing
    for d in t.deletion
        d.row isa Int && 1<=d.row<=length(mapping) &&
            intersect(clauses[mapping[d.row]],t.selected)==[d.column] || return nothing
    end
    return mapping
end

# A common answer must survive every applicable transport. Incompatible
# source answers fall back to a fresh lower solve, never first-source wins.
function reuse_cover_template(templates,clauses,sources)
    isempty(templates) && return nothing
    routes=NamedTuple[]
    for t in templates
        mapping=cover_transport(t,clauses)
        isnothing(mapping) || push!(routes,(;t.source,mapping,answer=Tuple(t.selected)))
    end
    isempty(routes) && return nothing
    paths=[(;generator=i,target=1,images=[r.answer]) for (i,r) in pairs(routes)]
    extension=extend_generators(getproperty.(paths,:images),[unique(getproperty.(routes,:answer))],paths)
    extension.status==:extended || return nothing
    selected=collect(Int,only(extension.answers))
    requirements=[(;source,columns) for (source,columns) in zip(sources,clauses)]
    deletion=[(;column,source=sources[findfirst(row->intersect(row,selected)==[column],clauses)])
              for column in selected]
    return (;source=first(routes).source,routes,cover=(;status=:covered,selected,requirements,
                                                     deletion,unresolved=eltype(sources)[]))
end

# Both readers owe the full fit and transport. Only the template reader
# requests a second serialization and reified lower templates.
cover_grammar()=[(;op,outer,inner) for op in (:equal,:different) for outer in (:any,:all) for inner in (:all,:any)]
function fit_cover_method(traces;reader=nothing)
    missing=(;status=:insufficient_sources,programs=NamedTuple[])
    Set(t.family for t in traces)==Set(("numeric_guard","count_decoder")) || return missing
    seen=Set{String}()
    for t in traces
        reads=unique([t.event;get(t,:reads,String[])])
        isdisjoint(seen,reads) || return missing
        union!(seen,reads)
    end
    # These inputs are frozen for this invocation only. Keep the original
    # order for template provenance, even though the method sorts its sources.
    identities=[hasproperty(t,:receipt) ? role_digest(t) : response_digest(t) for t in traces]
    sources=sort!(unique(identities))
    grammar=cover_grammar()
    evidence=cover_evidence.(traces)
    local_answers=[prepared_answers(grammar,e,id,reader) for (e,id) in zip(evidence,identities)]
    programs=reduce(intersect,local_answers)
    # Each trace can have more than one explanation. Require a *shared*
    # interpretation at the new task, under the fixed solver interface.
    lowerable=filter(p->p.outer==:all && p.inner==:any,grammar)
    paths=[(;generator=i,target=1,images=answers) for (i,answers) in pairs(local_answers)]
    transport=extend_generators(local_answers,[lowerable],paths)
    transport.status==:extended || return (;status=:no_verified_lowering,programs,sources,transport)
    method=(;version=1,programs=intersect(programs,lowerable),sources)
    return (;status=:generated,programs,method,identities,evidence,transport)
end

function discover_cover_method(traces;reader=nothing)
    fit=fit_cover_method(traces;reader)
    fit.status==:generated || return fit
    (;programs,method,identities,evidence,transport)=fit
    return (;status=:generated,programs,method,definition=response_digest(method),
        lower=[solver_template(t,id,e.deletion) for (t,id,e) in zip(traces,identities,evidence)],transport)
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

include("CoverGenerator.jl")
include("MethodPairs.jl")

"""Synthesize a problem conversion from raw records. The independent
checker sees a finished proposal and returns only a Boolean. It supplies
no matrix, program, accepted branch or expected result to the generator."""
function generate_cover_program(check,learned,columns,rows,sources;max_work=10000,lower=(),
                                reverse_order=false,order=nothing,generator=cover_generator(),fold_reads=nothing,modifier=nothing)
    learned.status==:generated || return (;status=:no_method)
    response_digest(learned.method)==learned.definition || return (;status=:withdrawn)
    !isempty(rows) && !isempty(columns) || return (;status=:empty_domain)
    length(rows)==length(sources) || throw(DimensionMismatch("One source per row"))
    plan=compile_cover_generator(generator,learned.method,order,reverse_order)
    left=common_generator_ports(columns,plan.columns)
    right=common_generator_ports(rows,plan.rows;collection=true)
    memo=CoverSolves()
    paths=NamedTuple[]
    # Only reuse the solved matrix. Each candidate still executes check,
    # even if a different reduction produced the identical loss rows.
    evaluated=ScopedReuse{Tuple,NamedTuple}(:method_cover)
    work=DiscoveryWork(max_work)
    function finish(status;solution=nothing,interrupted=nothing)
        executions=count(e->isnothing(e.value.source),values(evaluated.values))
        close(evaluated)
        return (;status,solution,paths,execution=cover_execution(memo,generator,interrupted),executions,work=work.used)
    end
    for base in plan.programs, a in left, b in right, quantifier in plan.folds
        losses=Vector{Int}[]
        for (j,row) in enumerate(rows)
            choices=Int[]
            ys=read_method_port(row,b)
            for (i,column) in enumerate(columns)
                discovery_step!(work) || return finish(:work_limit;interrupted=(;base.op,left=string.(a),
                    right=string.(b),quantifier,row=j,column=i))
                x=read_method_port(column,a)
                value=isnothing(fold_reads) ? reduce_answers(quantifier,(compare_ports(base.op,x,y) for y in ys)) :
                    observed_fold!(fold_reads,base.op,quantifier,x,ys)
                value && push!(choices,i)
            end
            push!(losses,choices)
        end
        key=Tuple(Tuple(row) for row in losses)
        for recovery in plan.recoveries
            program=(;base...,left=string.(a),right=string.(b),quantifier,recovery)
            result=reuse_value!(evaluated,key) do
                rebound=reuse_cover_template(lower,losses,sources)
                isnothing(rebound) ? (;source=nothing,cover=modified_cover_solve!(memo,losses,sources,plan,modifier)) : rebound
            end
            reused=evaluated.last_reused
            candidate=(;program,result.cover)
            accepted=check(candidate)===true
            path=(;program,reused,result.source,accepted)
            hasproperty(result,:routes) && (path=merge(path,(;result.routes)))
            push!(paths,path)
            accepted && return finish(:verified;solution=candidate)
        end
    end
    return finish(isempty(paths) ? :missing_ports : :unresolved)
end

# Resolve the submitted path without trusting either the inferred schema
# or a precomputed incidence table. Ambiguous wire names are not ports.
function submitted_port(row,path)
    for name in path
        row isa Union{NamedTuple,AbstractDict} || return nothing
        matching=[k for k in keys(row) if string(k)==name]
        length(matching)==1 || return nothing
        row=row[only(matching)]
    end
    return row
end

# The two consumers share the finite cover search, but do not share a
# namespace. A support slot is never an action code or a click coordinate.
const SupportNeed=NamedTuple{(:support,),Tuple{Int}}
const SupportRow=NamedTuple{(:event,:retained),Tuple{String,Vector{Int}}}
preservation_readable(s)=!isnothing(s.menu)
preservation_readable(::SupportRow)=true
preservation_missing(need,s)=need.action["id"] ∉ s.menu
preservation_missing(need::SupportNeed,s::SupportRow)=need.support ∉ s.retained
include("SupportPreservation.jl")

# Replay on the unsimplified task. A hitting set excludes OLD strategies.
# It is only a new requirement. The controller must still solve that task.
# An alternative conversion is verified for this finite input only.
function check_preservation_program(candidate,needs,strategies)
    (;program,cover)=candidate
    program.recovery==:requirement && program.outer==:all && program.inner==:any &&
        program.op in (:equal,:different) && program.quantifier in (:all,:any) || return false
    !isempty(needs) && !isempty(strategies) && length(strategies)==length(cover.requirements) || return false
    inputs=[submitted_port(n,program.left) for n in needs]
    all(strict_integer,inputs) || return false
    unresolved=Any[]
    for (row,s) in zip(cover.requirements,strategies)
        row.source==s.event || return false
        options=submitted_port(s,program.right)
        options isa AbstractVector && all(strict_integer,options) && preservation_readable(s) || return false
        missing=Int[]
        for (j,need) in pairs(needs)
            compare(y) = program.op==:equal ? inputs[j]==y : inputs[j]!=y
            loss=program.quantifier==:all ? all(compare,options) : any(compare,options)
            loss==preservation_missing(need,s) || return false
            loss && push!(missing,j)
        end
        row.columns==missing || return false
        isempty(missing) && push!(unresolved,s.event)
    end
    if cover.status==:unseparated
        return !isempty(unresolved) && cover.unresolved==unresolved && isempty(cover.selected) && isempty(cover.deletion)
    end
    isempty(unresolved) && isempty(cover.unresolved) && issorted(cover.selected) &&
        allunique(cover.selected) && all(i->i in eachindex(needs),cover.selected) || return false
    cover.status==:covered && all(s->any(j->preservation_missing(needs[j],s),cover.selected),strategies) ||
        return false
    getproperty.(cover.deletion,:column)==cover.selected || return false
    return all(cover.deletion) do d
        first_private=findfirst(s->preservation_missing(needs[d.column],s) &&
            all(k->k==d.column || !preservation_missing(needs[k],s),cover.selected),strategies)
        !isnothing(first_private) && strategies[first_private].event==d.source
    end
end

function run_preservation(learned,needs,strategies;kwargs...)
    cost=@timed generate_cover_program(learned,needs,strategies,[s.event for s in strategies];kwargs...) do candidate
        check_preservation_program(candidate,needs,strategies)
    end
    return (;proof=cost.value,elapsed_ns=compression_ns(cost),
        price=(;allocated=cost.bytes,compile_ns=round(Int,cost.compile_time*1e9),gc_ns=round(Int,cost.gctime*1e9)))
end

# One trace for one actual invocation. Lower answers remain bound to their
# original calls. The supplying arm must never be rerun to estimate itself.
function preservation_trace(measured,reads)
    (;proof,elapsed_ns,price)=measured
    answer=isnothing(proof.solution) ? nothing : response_digest(proof.solution.cover)
    return (;proof.status,proof.paths,proof.executions,proof.work,proof.execution,reads,elapsed_ns,price,answer)
end

function base_cover_search()
    grammar=(;version=1,programs=[(;op,outer=:all,inner=:any) for op in (:equal,:different)],sources=String[])
    return (;status=:generated,method=grammar,definition=response_digest(grammar))
end

"""Run controls only after freezing the primary result. Reuse the exact
measurement if the default-order arm was already the primary computation."""
function compare_discovery_transfer(learned,needs,strategies;max_work=10000,reference=nothing,
                                    generator=cover_generator(),modifier=nothing,trace_order=false)
    cold=base_cover_search()
    results=NamedTuple[]
    baseline=nothing
    original=nothing
    for (method,lower,reverse_order) in ((false,false,false),(false,true,false),(true,false,false),
                                         (true,true,false),(true,false,true))
        standard=method && !lower && !reverse_order
        collect_reference=trace_order && standard && isnothing(reference)
        fold_reads=collect_reference ? Int[] : nothing
        measured=standard && !isnothing(reference) ? reference :
            run_preservation(method ? learned : cold,needs,strategies;
                max_work,generator,lower=lower ? learned.lower : (),reverse_order,modifier,fold_reads)
        collect_reference && (original=preservation_trace(measured,fold_reads))
        run=measured.proof
        standard && (baseline=run)
        chosen=isnothing(run.solution) ? nothing : run.solution.program
        transfer=unique([r.source for p in run.paths for r in get(p,:routes,())])
        push!(results,(;method,lower,reverse_order,run.status,run.work,run.executions,
            attempts=length(run.paths),transfer,chosen,measured.elapsed_ns))
    end
    return (;baseline,results,original)
end

function discover_preservation(learned,needs,strategies;previous=nothing,cohort=nothing,max_work=10000,
                               generator=cover_generator(),method_pairs=false,modifier=nothing,trace_order=false)
    trace_order && !method_pairs && error("Attribution requires measured incidence reads")
    blocked=isempty(strategies) ? "no_success" : isempty(needs) ? "no_other_use" :
        any(s->isnothing(s.menu),strategies) ? "await_readable_menu" : nothing
    if !isnothing(blocked)
        return (;result=(;status=blocked,cover=nothing),audit=(;status=:not_triggered,reason=blocked))
    end
    # Choose exactly one producer before executing any target-specific work.
    # An absent transfer still has a typed base grammar. An invalidated
    # transfer or exhausted generation cannot borrow the comparison answer.
    base=isnothing(learned) || learned.status==:insufficient_sources
    base || learned.status==:generated || error("No verified lowering for this discovery record")
    search=base ? base_cover_search() : learned
    problem=response_digest((;needs,strategies))
    actual=response_digest(search.method)
    if actual!=search.definition
        audit=(;problem,status=:withdrawn,reason=:changed_definition,search.method,search.definition,
            actual,invalid_sources=[search.definition],producer=nothing)
        return (;result=(;status="pending_method",cover=nothing),audit)
    end
    order=base ? nothing : learn_method_order(search,previous,cohort,strategies)
    use_order=!isnothing(order) && order.status==:generated
    primary=base ? :base_search : use_order ? :learned_order : :default_order
    fold_reads=method_pairs ? Int[] : nothing
    measured=run_preservation(search,needs,strategies;max_work,generator,fold_reads,modifier,order=use_order ? order : nothing)
    proof=measured.proof
    proof.status==:withdrawn && error("Method changed within the frozen generation")
    result=if proof.status==:verified
        cover=proof.solution.cover
        (;status=cover.status==:covered ? "new_requirement" : "reuse_available",cover)
    else
        (;status="pending_method",cover=nothing)
    end
    audit=(;problem,search.definition,search.method,proof.status,proof.paths,proof.executions,proof.work,proof.execution,
        primary,measured.elapsed_ns,producer=proof.status==:verified ? primary : nothing)
    if method_pairs
        pairs=compare_method_pairs(problem,proof,fold_reads,needs,strategies)
        audit=merge(audit,(;pairs))
    end
    trace_order && (audit=merge(audit,(;measured.price)))
    if !base
        comparison=compare_discovery_transfer(search,needs,strategies;max_work,generator,
            reference=use_order ? nothing : measured,modifier,trace_order)
        isnothing(comparison.original) || (audit=merge(audit,(order_reference=comparison.original,)))
        audit=merge(audit,(comparison=comparison.results,))
        if !isnothing(previous)
            rewrite=order_comparison(order,measured,comparison.baseline)
            audit=merge(audit,(;rewrite))
        end
    end
    problem==response_digest((;needs,strategies)) || error("Preservation input changed during search")
    return (;result,audit)
end

include("OnlineRoleCovers.jl")

# Typed edits are learned from disjoint, independently replayed corrections.
include("RevisionPrograms.jl")
include("RevisionBindings.jl")
include("RevisionInduction.jl")
