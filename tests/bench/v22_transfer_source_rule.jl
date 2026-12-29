# Retain exactly the two checked demonstrations that proved one pure source.
# No saved answers, live readers, open obligations or visible history can pass.
function seal_source(k,seq,method)
    seq==20 && T.verify_revision_tasks(k) || error("Foreign source time")
    t=k.constructions.method_tasks[method]
    p=only(t.proofs)
    t.kind===:revision_method && isnothing(t.parent) && t.article.id==method &&
        p.rule.through==2seq+1 && p.a.purpose!=p.b.purpose &&
        p.a.effect==p.b.effect==:pure && p.a.phase==p.b.phase==:before &&
        isdisjoint(T.revision_roots_for(p.a),T.revision_roots_for(p.b)) &&
        isdisjoint(p.support,k.dependencies.invalid) || error("Foreign source")
    token=(;method,p.rule.claim,t.definition,evidence=p.support,p.rule.body.discovery)
    deepcopy((;token,p.a,p.b))
end

function transfer_source!(fresh,source)
    isempty(fresh.constructions.method_tasks) || error("Contaminated starting library")
    record=T.publish_revision!(fresh,deepcopy(source.a),deepcopy(source.b))
    token=source.token
    record.status===:published && isnothing(record.parent) && record.generation==1 &&
        record.id==token.method && record.definition==token.definition &&
        record.claim==token.claim && record.support==token.evidence &&
        record.discovery==token.discovery && only(T.revision_publications(fresh))==token.method &&
        length(fresh.constructions.method_tasks)==1 && T.verify_revision_tasks(fresh) ||
        error("Changed publication")
    token
end
