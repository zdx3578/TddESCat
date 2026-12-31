# This learner receives checked edit examples. It knows no game, question,
# training family, fixed head pair, prediction outcome or phase name.
function revision_prediction(term,rows,answers,query)
    length(rows)==length(answers) || throw(DimensionMismatch("Missing revision verdicts"))
    f=method_functor(term,length(query))
    checked_revision_prediction(f,PurePrograms.revision(f),rows,answers,query)
end

function checked_revision_prediction(f,proof,rows,answers,query)
    length(rows)==length(answers) || throw(DimensionMismatch("Missing revision verdicts"))
    output=nothing
    k=revision_key(f,query)
    proof.status=="verified" && isequal(PurePrograms.run(proof.body,query),k) ||
        error("Inconsistent visible revision query")
    for (row,v) in zip(rows,answers)
        revision_key(f,row)==k || continue
        !isnothing(output) && !isequal(v,output) && return nothing
        output=v
    end
    output
end

revision_roots_for(r)=sort!(unique(String[r.events;r.test;get(r,:dependencies,String[])]))

# Factorization on the *old evidence*. No later label is used to generate
# the shape, choose an argument, or decide which occurrence is eligible.
function revision_verdict(r)
    r.phase===:before && r.effect===:pure || return :unsafe
    r.at isa Int && r.issued isa Int && r.settled isa Int && 0<r.at<r.issued<r.settled ||
        return :chronology
    length(r.rows)==length(r.events)==length(r.target)>1 && allunique(r.events) &&
        all(!isempty,r.events) && !isempty(r.test) && r.test ∉ r.events || return :overlap
    width=length(r.query)
    all(y->y isa Int,r.target) && r.actual isa Int && all(x->x isa Int,r.query) || return :unsafe
    all(x->length(x)==width && all(v->v isa Int,x),r.rows) && allunique(r.ports) &&
        all(i->i isa Int && 0<i<width,r.ports) || return :unbound
    old=method_functor(r.old,width)
    new=method_functor(r.new,width)
    term_shape(r.old)==term_shape(r.new) && return :unchanged
    prior=Dict{Any,Any}()
    post=Dict{Any,Any}()
    conflict=false
    for (row,y) in zip(r.rows,r.target)
        k=revision_key(old,row)
        v=revision_key(new,row)
        conflict |= !isequal(get!(prior,k,y),y)
        isequal(get!(post,v,y),y) || return :unrepaired
    end
    conflict || return :no_obstruction
    answer=get(post,revision_key(new,r.query),nothing)
    isnothing(answer) && return :unobserved
    answer==r.actual ? :observed : :refuted
end

# An output parameter can only be a projection of a known old operand,
# a read offered by the new request, or a well-typed composite of those.
# Its two demonstration-specific values never become a lookup table.
function revision_binding(a,b,x,y,visible)
    if x isa Slot && y isa Slot
        if x.index==y.index==0
            return (:old,)
        end
        i=findfirst(==(x.index),a.ports)
        !isnothing(i) && i<=visible && i<=length(b.ports) && b.ports[i]==y.index &&
            return (:port,i)
        return nothing
    end
    if x isa Call && y isa Call && x.name==y.name && length(x.children)==length(y.children)
        parts=[revision_binding(a,b,u,v,visible) for (u,v) in zip(x.children,y.children)]
        any(isnothing,parts) || return (:combine,x.name,Tuple(parts))
    end
    nothing
end

function bound_revision_term(expr,old,ports)
    expr[1]===:old && return old
    expr[1]===:port && return expr[2] in eachindex(ports) ? Slot(ports[expr[2]]) : nothing
    expr[1]===:combine && expr[2] in ("read","join") || return nothing
    args=[bound_revision_term(sub,old,ports) for sub in expr[3]]
    any(isnothing,args) && return nothing
    Call(expr[2],ConceptTerm[args...])
end

# Every occurrence of a parameter consumes the same argument. Verify the
# quotient and the simultaneous assignment independently of the matcher.
function revision_sharing(pattern,left_args,right_args)
    occurrences=Int[]
    function visit(t)
        if t isa Parameter
            push!(occurrences,1+t.index)
        elseif t isa Call
            foreach(visit,t.children)
        else
            throw(ArgumentError("Unbound revision template"))
        end
    end
    visit(pattern)
    n=length(left_args)
    sort(unique(occurrences))==collect(1:n) || error("Missing revision argument")
    bindings=collect(zip(term_shape.(left_args),term_shape.(right_args)))
    allunique(bindings) || error("Lost sharing in the revision")
    if !isnothing(NativeActionCategory.CHANNEL[])
        left=NativeActionCategory.labels(first.(bindings)[occurrences])
        right=NativeActionCategory.labels(last.(bindings)[occurrences])
        image=NativeActionCategory.projection(occurrences,left,right)
        image.classes==n && image.conflicts==0 || error("Invalid native parameter quotient")
    else
        isnothing(LIVE_AUTHORITY[]) || error("Missing parameter quotient authority")
    end
    singleton=[[i] for i in 1:n]
    paths=[(;generator=i,target=i,images=[i]) for i in occurrences]
    check=extend_generators(singleton,singleton,paths;max_work=max(1,2length(paths)+n))
    check.status===:extended && check.generators==check.answers==collect(1:n) ||
        error("Unrestorable method arguments")
    occurrences
end

function revision_material(body)
    material=(;version=1,pattern=term_shape(body.pattern),body.sorts,body.bindings,
              body.occurrences,body.phase,body.effect)
    haskey(body,:discovery) ? merge(material,(;version=2,body.discovery)) : material
end
revision_definition(body)=response_digest(revision_material(body))

# A literal reader can fail, too. Its concrete key and the paid counterexample
# survive its retirement; they confer no rights on the withdrawn reader.
# Local to one pass. Only a closed projection and its proof depend solely on
# width and ordered slot numbers. Never store examples, outcomes, signatures
# of the caller, or a verdict in this table.
repair_programs()=Dict{Tuple{Int,Tuple{Vararg{Int}}},NamedTuple}()

function valid_repair(r,programs=nothing)
    f=r.failure
    j=length(r.rows)
    f.row==j>1 && r.events[j]==f.event && f.issued<f.settled<=r.at || return false
    key=revision_term(Slot(0),f.ports)
    f.program==term_shape(key) && f.expected!=r.target[j] || return false
    examples=r.rows[1:j-1]
    targets=r.target[1:j-1]
    query=r.rows[j]
    if isnothing(programs) || !(f.ports isa Vector{Int})
        return revision_prediction(key,examples,targets,query)==f.expected
    end
    width=length(query)
    compiled=get!(programs,(width,Tuple(f.ports))) do
        graph=method_functor(key,width)
        (;graph,proof=PurePrograms.revision(graph))
    end
    checked_revision_prediction(compiled.graph,compiled.proof,examples,targets,query)==f.expected
end

function discover_revision_method(a,b;visible=typemax(Int),parent=nothing)
    roots=[revision_roots_for(x) for x in (a,b)]
    isdisjoint(roots...) || return (;status=:overlap)
    for r in (a,b)
        status=revision_verdict(r)
        status===:observed || return (;status)
    end
    if isnothing(parent) && (get(a,:learn_bindings,false) || get(b,:learn_bindings,false))
        all(r->isnothing(get(r,:failure,nothing)) || (isnothing(r.failure.parent) && valid_repair(r)),(a,b)) ||
            return (;status=:not_a_correction)
    end
    if !isnothing(parent)
        isdisjoint(parent.roots,union(roots...)) && parent.through<min(a.at,b.at) ||
            return (;status=:dependent_revision)
        all(r->revision_counterexample(parent,r),(a,b)) || return (;status=:not_a_correction)
    end
    edits=map((a,b)) do x
        Call("edit",x.old,x.new)
    end
    scheme=anti_unify(edits...,REVISION_SIGNATURE;left_slots=revision_sorts(length(a.query)),
                      right_slots=revision_sorts(length(b.query)))
    isnothing(scheme) && return (;status=:incompatible)
    (;pattern,sorts,left_args,right_args)=scheme
    pattern isa Call && pattern.name=="edit" || return (;status=:incompatible)
    bindings=Tuple[]
    missing=Int[]
    for (i,(x,y)) in enumerate(zip(left_args,right_args))
        binding=revision_binding(a,b,x,y,visible)
        if isnothing(binding)
            push!(missing,i)
        else
            push!(bindings,binding)
        end
    end
    isempty(missing) || return (;status=:unbound,missing)
    occurrences=revision_sharing(pattern,left_args,right_args)
    body=(;pattern,sorts,bindings,occurrences,phase=:before,effect=:pure)
    if get(a,:learn_bindings,false) || get(b,:learn_bindings,false)
        get(a,:learn_bindings,false) && get(b,:learn_bindings,false) || return (;status=:incompatible)
        discovery=induce_port_search(a,b)
        isnothing(discovery) && return (;status=:unrestorable)
        body=merge(body,(;discovery))
    end
    definition=revision_definition(body)
    ancestor=isnothing(parent) ? nothing : parent.definition
    definition==ancestor && return (;status=:same_method,definition)
    through=max(a.settled,b.settled)
    allroots=sort!(unique(String[roots[1];roots[2];isnothing(parent) ? String[] : parent.roots]))
    lineage=(;definition,roots=allroots,through,parent=ancestor,
               generation=isnothing(parent) ? 1 : parent.generation+1)
    rule=(;status=:generated,body,lineage...,claim=response_digest(lineage))
    for r in (a,b)
        # Replay uses a fresh binding and the actual pre-revision request.
        c=materialize_revision(rule,r.old,r.ports,length(r.query))
        c.status===:generated && term_shape(c.term)==term_shape(r.new) || return (;status=:unrestorable)
    end
    rule
end

function materialize_revision(rule,old,ports,width;effect=:pure,withdrawn=(),events=(),at=nothing)
    body=rule.body
    rule.claim==response_digest((;rule.definition,rule.roots,rule.through,rule.parent,rule.generation)) ||
        return (;status=:changed_lineage)
    rule.definition==revision_definition(body) && body.phase===:before && body.effect===effect===:pure ||
        return (;status=:unsafe)
    !isnothing(at) && at<=rule.through && return (;status=:chronology)
    isdisjoint([rule.definition;rule.roots],withdrawn) || return (;status=:withdrawn)
    isdisjoint(events,rule.roots) || return (;status=:overlap)
    allunique(ports) && all(i->i isa Int && 0<i<width,ports) || return (;status=:missing_port)
    args=ConceptTerm[]
    for binding in body.bindings
        arg=bound_revision_term(binding,old,ports)
        isnothing(arg) && return (;status=:missing_port)
        push!(args,arg)
    end
    slots=revision_sorts(width)
    [infer_term(x,REVISION_SIGNATURE;slots).sort for x in args]==body.sorts ||
        return (;status=:incompatible)
    edit=instantiate_term(body.pattern,args)
    term_shape(first(edit.children))==term_shape(old) || return (;status=:incompatible)
    term=last(edit.children)
    dpo=revision_pushouts(old,term,width)
    dpo.status===:rewritten || return dpo
    functor=method_functor(term,width)
    PurePrograms.revision(functor).status=="verified" ||
        error("Revision translation failed before installation")
    (;status=:generated,term,dpo,functor)
end

# Reproduce the parent on exactly the original request. A wrong independent
# answer, not a missing branch or a later caller's desired value, starts a
# generation. The new repair and its review both follow this counterexample.
function revision_counterexample(parent,r)
    failure=get(r,:failure,nothing)
    isnothing(failure) && return false
    failure.parent==parent.definition && parent.through<failure.issued<failure.settled<=r.at &&
        1<failure.row<=length(r.rows) && r.events[failure.row]==failure.event || return false
    prior=materialize_revision(parent,r.old,failure.ports,length(r.query);at=failure.issued,
                               events=r.events,withdrawn=())
    prior.status===:generated && term_shape(prior.term)==failure.program || return false
    seen=1:failure.row-1
    expected=revision_prediction(prior.term,r.rows[seen],r.target[seen],r.rows[failure.row])
    !isnothing(expected) && expected==failure.expected && expected!=r.target[failure.row]
end
