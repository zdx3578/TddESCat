const EFFECT_ANSWER_FIELDS=(:channel,:context,:window,:phase,:value,:holds,:semantics,:before_ref,:action)

effect_answer_key(query) =
    (map(k->response_field(query,k),EFFECT_ANSWER_FIELDS),effect_operand_digest(query))

same_effect_answer(a,b) = isequal(effect_answer_key(a),effect_answer_key(b))

function joint_effect_proof(q)
    response_field(q,:joint_effect_proof,false) && return true
    expression=response_field(q,:expression)
    return !isnothing(expression) && !isnothing(response_field(expression,:joint_output))
end

"""Freeze the required queries of the actual control use, including a sole available basis."""
function frozen_effect_primary(adopted,claims)
    length(adopted)>1 && all(p->string(response_field(p,:kind))=="effect",adopted) || return nothing
    origin(p)=(response_field(p,:question),response_field(p,:consumer))
    allequal(origin(p) for p in adopted) || return nothing
    ordered=sort(collect(adopted);by=p->response_field(p,:query_ref))
    refs=[response_field(p,:query_ref) for p in ordered]
    allunique(refs) || error("A control use repeats a required effect query")
    declared=Dict(response_field(q,:query_ref)=>q for q in claims)
    selected=[declared[ref] for ref in refs]
    versions=unique(response_field(q,:definition_version) for q in selected)
    length(versions)==1 && allunique(response_field(q,:channel) for q in selected) || return nothing
    joint_ports=findall(joint_effect_proof,selected)
    confirmations=[response_field(ordered[i],:control_validation) for i in joint_ports]
    all(v->!isnothing(v) && response_field(v,:event) isa String,confirmations) &&
        allequal(response_field(v,:event) for v in confirmations) ||
        error("The adopted effect ports lack one frozen joint confirmation")
    return (version=only(versions),queries=refs,joint_ports)
end

function alternate_effect_validation(q,feedback,confirmation_groups)
    response_field(q,:guard)=="proven" && response_field(q,:holds)===true &&
        !isnothing(response_field(q,:qualification_origin)) && isempty(response_field(q,:output_revalidation,())) ||
        return nothing
    row=get(feedback,(q.definition,q.qualification),nothing)
    validation=effect_control_support(row)
    (isnothing(validation) || !hasproperty(row,:control_validation) ||
        joint_effect_proof(q) && !get(row,:joint,false)) && return nothing
    return outside_confirmation_sources(confirmation_groups,validation.event,control_training_reads(q)) ?
        validation.event : nothing
end

"""Freeze already validated alternatives for every port read by the selected control use."""
function frozen_effect_alternatives(adopted,claims,feedback,confirmation_groups;preserve_joint_ports=false,
                                    include_planned_control=false)
    isempty(adopted) && return NamedTuple[]
    use=first(adopted)
    (use.consumer==:base || include_planned_control && use.consumer in (:program,:public_goal)) || return NamedTuple[]
    all(p->p.kind==:effect && p.consumer==use.consumer && p.question==use.question,adopted) || return NamedTuple[]
    declarations=Dict(q.query_ref=>q for q in claims)
    selected=[declarations[p.query_ref] for p in sort(adopted;by=p->p.query_ref)]
    all(q->!isnothing(response_field(q,:qualification_origin)),selected) || return NamedTuple[]
    versions_used=unique(q.definition_version for q in selected)
    length(versions_used)==1 || return NamedTuple[]
    original=only(versions_used)
    channels=Set(q.channel for q in selected)
    length(channels)==length(selected) || return NamedTuple[]
    required_joint=preserve_joint_ports ? findall(joint_effect_proof,selected) : Int[]
    versions=Dict{String,Vector{NamedTuple}}()
    for q in values(declarations)
        q.definition_version==original && continue
        push!(get!(Vector{NamedTuple},versions,q.definition_version),q)
    end
    bases=NamedTuple[]
    for version in sort!(collect(keys(versions)))
        rows=versions[version]
        Set(q.channel for q in rows)==channels || continue
        joint_ports=if preserve_joint_ports
            found=findall(p->any(q->q.channel==p.channel && joint_effect_proof(q),rows),selected)
            issubset(required_joint,found) || continue
            found
        else
            any(joint_effect_proof,rows) ? eachindex(selected) : ()
        end
        qualified=Dict(q.query_ref=>alternate_effect_validation(q,feedback,confirmation_groups) for q in rows)
        ports=[sort!([q.query_ref for q in rows if !isnothing(qualified[q.query_ref]) && same_effect_answer(p,q) &&
                      (!preserve_joint_ports || i ∉ joint_ports || joint_effect_proof(q))])
            for (i,p) in pairs(selected)]
        any(isempty,ports) && continue
        joint=!isempty(joint_ports)
        if joint
            common=reduce(intersect,(Set(qualified[q] for q in ports[i]) for i in joint_ports))
            isempty(common) && continue
            for i in joint_ports
                filter!(q->qualified[q] in common,ports[i])
            end
        end
        basis=(;version,joint,ports)
        push!(bases,preserve_joint_ports ? merge(basis,(;joint_ports)) : basis)
    end
    return bases
end

function effect_basis_witnesses(alternatives,declarations,selected_refs,proof,companions;primary=nothing)
    isempty(selected_refs) && return NamedTuple[]
    original=[declarations[ref] for ref in selected_refs]
    basis=(version=first(original).definition_version,joint=any(joint_effect_proof,original),
        ports=[[proof(q);proof.(companions(q))] for q in original])
    isnothing(primary) || (basis=merge(basis,(joint_ports=response_field(primary,:joint_ports),)))
    bases=NamedTuple[basis]
    for alternate in alternatives
        witness=(;alternate.version,alternate.joint,ports=[[proof(declarations[ref]) for ref in refs] for refs in alternate.ports])
        push!(bases,hasproperty(alternate,:joint_ports) ? merge(witness,(;alternate.joint_ports)) : witness)
    end
    return bases
end

function surviving_effect_basis(feedback,bases,lane)
    for basis in bases
        joint_ports=get(basis,:joint_ports,basis.joint ? eachindex(basis.ports) : ())
        ready=map(eachindex(basis.ports)) do i
            reads=NamedTuple[]
            for witness in basis.ports[i]
                if i in joint_ports
                    row=get(feedback,(witness.definition,witness.qualification),nothing)
                    (isnothing(row) || !get(row,:joint,false)) && continue
                end
                live=surviving_effect_read(feedback,witness;control=true)
                isnothing(live) || push!(reads,live)
            end
            return reads
        end
        any(isempty,ready) && continue
        if !isempty(joint_ports)
            common=reduce(intersect,(Set(r.event for r in ready[i]) for i in joint_ports))
            delete!(common,nothing)
            isempty(common) && continue
            source=minimum(common)
            for i in joint_ports
                filter!(r->r.event==source,ready[i])
            end
        end
        survivors=first.(ready)
        return (;survivors[lane]...,basis=(;basis.version,queries=getproperty.(survivors,:query)))
    end
    return nothing
end
