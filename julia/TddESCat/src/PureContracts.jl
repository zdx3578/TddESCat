# A consumer commits to its phase, scope, supported origins and concrete
# input independently of any proposed graph. No wider use can be inferred
# just from a successful application to the current table.
const PRODUCT="unary-product/1"
denied(reason)=(;status=:unproved,obligation=reason,authority=false)

function demand(view,consumer;at,parent,roots,build,scope="nonempty")
    consumer in ("agreement","changed") || return denied("consumer")
    scope in ("one","nonempty") || return denied("scope")
    view.phase=="receipt" && view.complete===true && view.headers==[3] ||
        return denied("interface")
    T.check_relation_data(view)
    scope=="one" && view.domain[1]!=1 && return denied("scope")
    at isa Int && at>0 && parent isa String && !isempty(parent) &&
        build isa String && !isempty(build) && !isempty(roots) &&
        all(r->r isa String && !isempty(r),roots) && allunique(roots) || return denied("source")
    binding=(;version=PRODUCT,view.phase,role=only(view.roles),axis=1,output=2,consumer,scope,
        view.domain,input=T.semantic_hash(view.inputs),at,parent,roots=collect(roots),build)
    (;status=:ready,binding,seal=T.semantic_hash(binding),authority=false)
end

function inspect(proof,view,request;at,parent,roots,invalid=())
    request isa NamedTuple && get(request,:status,nothing)===:ready &&
        get(request,:binding,nothing) isa NamedTuple &&
        all(k->haskey(request.binding,k),(:scope,:consumer,:build)) &&
        get(request,:seal,nothing)==T.semantic_hash(request.binding) || return denied("demand")
    (;consumer,scope,build)=request.binding
    request==demand(view,consumer;at,parent,roots,build,scope) || return denied("binding")
    proof.status=="verified" && proof.body.output=="finite/2" &&
        length(proof.body.ports)==1 && first(proof.body.ports).sort=="finite/3" &&
        isequal(first(proof.body.ports).role,only(view.roles)) || return denied("projection")
    !isdisjoint((parent,request.seal),invalid) &&
        return (;status=:withdrawn,authority=false)
    evaluation=apply(proof,view.inputs;view.phase,origin=request.seal,roots=collect(roots),
        view.roles,build,view.domain,invalid)
    evaluation.status=="checked" || return evaluation.obligation=="withdrawn" ?
        (;status=:withdrawn,authority=false) : denied(evaluation.obligation)
    report=challenge(proof,consumer)
    report.status=="unproved" && return denied(report.obligation)
    # The product checks every nonempty length. A shortest counterexample
    # of length two refutes widening but does not revoke a singleton use.
    bad=report.bad
    scope=="one" && !isnothing(bad) && length(bad)>1 && (bad=nothing)
    status=isnothing(bad) ? :proved : :refuted
    claim=(;status=String(status),request=request.seal,proof.definition,evaluation.application,
        evaluation.output,bad,report,authority=false)
    seal=T.semantic_hash(claim)
    !isdisjoint((seal,evaluation.application),invalid) && return (;status=:withdrawn,authority=false)
    (;claim...,status,seal)
end

function check_edit(old,proof,rule,view,value,request;at,parent,roots,invalid=())
    before=inspect(old,view,request;at,parent,roots,invalid)
    before.status in (:proved,:refuted) || return before
    after=inspect(proof,view,request;at,parent,roots,invalid)
    after.status in (:proved,:refuted) || return after
    after.output==T.semantic_hash(value) || error("Inconsistent edited application")
    id=T.semantic_hash((;editor=rule.id,before=before.seal,after=after.seal))
    id in invalid && return (;status=:withdrawn,authority=false)
    audit=(;id,request,before,after,editor=rule.id)
    (;status=after.status,audit,authority=false)
end
