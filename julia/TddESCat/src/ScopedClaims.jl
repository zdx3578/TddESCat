# Every ordinary declaration already owns its prediction. Only materialize
# extra edges for served queries and for constructed expressions. This avoids
# expanding all aliases in the scalar portfolio to attach an empty audience.
const SCOPED_USE_VERSION=1

# Keep each question's exact query list on its existing owner. These rows
# reference that list and the control ports instead of coupling every alias
# with every purpose. A grant has to be checked again at settlement.
function scoped_services(contracts,adopted)
    rows=NamedTuple[]
    controlled=Set(p.question for p in adopted if get(p,:kind,nothing)==:effect)
    seen=Set{String}()
    for c in contracts
        c.question in seen && error("A served question has two contracts")
        push!(seen,c.question)
        use=get(c,:control_use,nothing)
        experiment=c.source in (:experiment,:effect_discrimination,:intervention) ||
            any(k->hasproperty(c,k),(:projected_distinction,:construction_probe,:repair_probe,
                :role_binding_probe,:residual_omission_probe,:spatial_probe))
        roles=String["service"]
        isempty(c.queries) || push!(roles,"accompanying")
        experiment && push!(roles,"experiment")
        !isnothing(use) && isnothing(use.grant) && push!(roles,"control_validation")
        (c.question in controlled || !isnothing(use) && !isnothing(use.grant)) && push!(roles,"control")
        target=isnothing(use) ? nothing : use.scope
        push!(rows,(;reader=c.question,roles,target,queries=length(c.queries)))
    end
    issubset(controlled,seen) || error("Adopted proof has no served question")
    return sort!(rows;by=r->r.reader)
end

function scoped_proof_paths(q)
    origin=get(q,:qualification_origin,nothing)
    reads=get(q,:output_reads,())
    (isempty(reads) || isnothing(origin)) && return ()
    paths=Tuple[(first(reads).definition,origin.evidence,origin.question)]
    for p in get(origin,:ancestor_evidence,())
        any(r->r.definition==p.definition,reads) || continue
        push!(paths,(p.definition,p.evidence,p.question))
    end
    return unique!(paths)
end

function freeze_scoped_uses(claims,contracts,adopted,lineage)
    services=scoped_services(contracts,adopted)
    contracts_by_id=Dict(c.question=>c for c in contracts)
    methods=Dict{Tuple,Set{String}}()
    for row in lineage
        hasproperty(row,:methods) || continue
        union!(get!(Set{String},methods,(row.query,row.definition,row.proof,row.question)),row.methods)
    end
    rows=Dict{String,NamedTuple}()
    function record(q)
        query=q.query_ref
        paths=scoped_proof_paths(q)
        isempty(paths) && return
        uses=Set{Tuple}()
        for service in services
            c=contracts_by_id[service.reader]
            if query in c.queries
                push!(uses,("accompanying",c.question,nothing))
                "experiment" in service.roles && push!(uses,("experiment",c.question,nothing))
                if !isnothing(service.target) && any(p->p.query==query,c.control_use.ports)
                    role=isnothing(c.control_use.grant) ? "control_validation" : "control"
                    push!(uses,(role,c.question,service.target))
                end
            end
            any(p->get(p,:kind,nothing)==:effect && p.query_ref==query && p.question==c.question,adopted) &&
                push!(uses,("control",c.question,service.target))
        end
        for (definition,proof,question) in paths
            invoked=get(methods,(query,definition,proof,question),())
            jobs=Iterators.flatten(((("prediction","effect",nothing),),uses,
                (("method_evaluation",m,nothing) for m in invoked)))
            for (purpose,reader,target) in jobs
                scope=semantic_hash([q.definition,q.definition_version,q.qualification,q.action,string(q.window),
                    q.phase,q.port,string(q.semantics),purpose,reader,target])
                id=semantic_hash([query,definition,proof,question,scope])
                row=(;id,query,definition,proof,question,version=q.definition_version,scope,purpose,reader,target)
                get!(rows,id,row)==row || error("Changed the identity of a scoped obligation")
            end
        end
    end
    foreach(record,output_readers(claims))
    constructed=NamedTuple[rows[id] for id in sort!(collect(keys(rows)))]
    return (;services,constructed)
end
