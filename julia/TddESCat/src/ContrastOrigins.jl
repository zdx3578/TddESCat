# Keep proof inputs separate from positive guard witnesses. A local partition
# may predict its own port perfectly and disagree with the joint response.
function remember_contrast!(bank,key,p,kind)
    push!(get!(Vector{NamedTuple},bank,key),(;kind,p.scope,p.ids,p.reads,p.counts,p.positive,
        p.known,revision=p.diagram.revision,evaluation=p.diagram.evaluation,positions=p.diagram.origins,
        refines=p.proof.truth==proven))
end

contrast_revisions(g)=[o.version for o in g.origins]
contrast_guard_reads(g)=sort!(unique!(String[id for o in g.origins for id in o.reads]))

function restore_guard_proofs(guard)
    isempty(guard.origins) && return guard
    expected=Set(response_digest(predicate_record(t)) for a in guard.atoms for t in guard_leaves(a)
        if inner_predicate(t) isa Union{ContrastGuard,GapGuard})
    for o in guard.origins
        o.schema===1 && o.atom in expected && o.version==response_digest(Base.structdiff(o,(;o.version))) ||
            throw(ArgumentError("Changed local contrast proof"))
        delete!(expected,o.atom)
    end
    isempty(expected) || throw(ArgumentError("Missing local contrast proof"))
    return guard
end

function contrast_binding(row,role)
    binding=role.relation_binding
    role_id=isnothing(binding) ? nothing : relation_binding_identity(binding)
    return semantic_hash((;before=row.before_id,shape=size(row.before),role.delta,role_id))
end

contrast_label(t)=t==unknown_truth ? nothing : t==proven

function bind_contrast_origins(guard,bank,rows,chosen,actions,group,label,test,guard_keys;consumer)
    isempty(bank) && return guard
    used=Dict{String,MotionPredicate}()
    for atom in guard.atoms, term in guard_leaves(atom)
        inner_predicate(term) isa Union{ContrastGuard,GapGuard} || continue
        used[guard_keys(term)]=term
    end
    isempty(used) && return guard
    ids=Dict(r.event_id=>i for (i,r) in pairs(rows))
    bindings=Dict{Tuple{Int,Int},String}()
    retained=NamedTuple[]
    for key in sort!(collect(keys(used)))
        atom=used[key]
        definition=dimension_material(contrast_definition(inner_predicate(atom)))
        # The destination labels and readings are recomputed over its entire
        # domain, including unknowns and rival bindings outside the source.
        trials=[(;id=rows[i].event_id,before=rows[i].before_id,command=actions[i],
            label=contrast_label(label(i)),value=contrast_label(test(atom,i))) for i in group]
        sources=NamedTuple[]
        reads=String[id for t in trials for id in (t.id,t.before)]
        for origin in bank[key]
            slot=origin.scope.slot
            indices=[ids[id] for id in origin.ids]
            members=map(indices) do i
                get!(bindings,(i,slot)) do
                    contrast_binding(rows[i],chosen[i].roles[slot])
                end
            end
            append!(reads,origin.reads)
            push!(sources,(;origin...,members,predecessors=[rows[i].before_id for i in indices]))
        end
        sort!(unique!(reads))
        # No inferred labels on unread examples, even if all known cuts
        # refined their source outcomes.
        missing=[t.id for t in trials if isnothing(t.label) || isnothing(t.value)]
        exceptions=[t.id for t in trials if !isnothing(t.label) && !isnothing(t.value) && t.label!=t.value]
        body=(;schema=1,consumer,atom=response_digest(predicate_record(atom)),definition=definition.name,
            sources,trials,reads,missing,exceptions)
        push!(retained,(;body...,version=response_digest(body)))
    end
    return GuardSearch(guard.atoms,guard.support,guard.excluded,guard.unresolved,guard.complete,
        guard.feasible,guard.visited,guard.frontier,guard.local_support,retained)
end
