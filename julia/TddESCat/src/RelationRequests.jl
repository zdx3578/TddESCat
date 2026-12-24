# A host-specialized continuation for the nonescaping "return to caller"
# case. The schema is closed at load time. Each call still binds the actual
# target, version, public frame, slot and ordered atom occurrences.
function fixed_relation_interface(purpose)
    member=purpose===:filter
    member || purpose===:predict || throw(ArgumentError("Unexpected relation use"))
    dimension=DimensionDefinition(member ? :member : :relation,:range,"public-rows";uses=(purpose,))
    op=ComputationOperation(dimension,(:name,:range),member ? :truth : :table)
    owner=computation_instance("before/"*string(purpose),op)
    site=computation_site(op,("term",()))
    code=lower_computation_requests((site,),(),(owner,);purpose,phase=:before,allowed=())
    return (;op,receiver=only(code.steps).receiver,code.definition)
end

const MEMBER_RELATION_INTERFACE=fixed_relation_interface(:filter)
const OUTPUT_RELATION_INTERFACE=fixed_relation_interface(:predict)

function authorize_relation_atom!(occurrences,evaluation,compiled,node,purpose)
    name=node["operator"]
    if haskey(compiled.definitions,name)
        body=instantiate_wire(compiled.definitions[name]["body"],node["args"])
        return authorize_relation_atom!(occurrences,evaluation,compiled,body,purpose)
    end
    op=compiled.registry[name]
    desc=op["descriptor"]
    if desc["kind"]=="Atom"
        key=bound_relation_atom(evaluation,desc["layout"],only(node["args"]))
        table=get(evaluation.atoms,key,nothing)
        if !isnothing(table)
            table.scope==evaluation.scope && (table.role===:observation || purpose===:predict && table.role===:input) ||
                error("Unauthorized relation scope or role")
            table.columns==query_columns(compiled.signature,op["output"]) ||
                error("Unexpected relation input header")
            if !isnothing(table.completion_ref)
                proof=evaluation.witnesses[table.completion_ref]
                proof["scope"]==scope_identity(evaluation.scope) &&
                    all(x->get(evaluation.sequence_by_event,x,evaluation.cutoff)<evaluation.cutoff,
                        proof["event_reads"]) || error("Completion outside the public cutoff")
            end
        end
        push!(occurrences,key)
    else
        desc["kind"]=="ExpectedRows" && purpose!==:predict && error("Forecast used as observation")
        for arg in node["args"]
            authorize_relation_atom!(occurrences,evaluation,compiled,arg,purpose)
        end
    end
    return nothing
end

function checked_relation_request(compiled,evaluation,purpose;target=nothing)
    evaluation.scope.phase=="before" && all(==("SceneBefore"),compiled.slots) ||
        error("Relation request crossed the before boundary")
    header=query_columns(compiled.signature,compiled.sort)
    interface=if purpose===:filter
        length(header)==1 && relation_value(first(header)[1],target) ||
            throw(ArgumentError("Membership requires a typed bound target"))
        MEMBER_RELATION_INTERFACE
    elseif purpose===:predict && isnothing(target)
        OUTPUT_RELATION_INTERFACE
    else
        throw(ArgumentError("Invalid relation request purpose"))
    end
    occurrences=String[]
    authorize_relation_atom!(occurrences,evaluation,compiled,compiled.wire,purpose)
    binding=relation_slot_identity(evaluation)
    context=computation_context(Tuple(scope_identity(evaluation.scope)),evaluation.cutoff,binding,occurrences)
    range=purpose===:filter ? (target,) : ntuple(_->nothing,length(header))
    site=computation_site(interface.op,(wire_text(compiled.wire),range);
        instance=interface.receiver,reads=occurrences)
    return (;kind="request",interface.definition,context,site)
end

# Round trips of an inspected program are charged to the caller. Debugging
# may attach a local collector but cannot change the authorization path.
const RELATION_REQUEST_TRACE=Base.ScopedValues.ScopedValue{Union{Nothing,Vector{NamedTuple}}}(nothing)
function with_relation_range_cost(f)
    isnothing(ACTIVE_EXECUTION[]) && isnothing(RELATION_REQUEST_TRACE[]) && return f()
    return Base.ScopedValues.with(f,RELATION_RANGE_COST=>RelationRangeCost(current_task(),nothing,0,0,0,0,0,0))
end

function record_relation_request!(request,route,answer,start,authorized;work=nothing)
    stop=time_ns()
    audit=RELATION_REQUEST_TRACE[]
    trace=ACTIVE_EXECUTION[]
    member=request.site.op.answer===:truth
    t=RELATION_RANGE_COST[]
    if !isnothing(t) && t.owner===current_task()
        work=(;t.first,t.probes,t.hits,t.sorted,t.columns,handler=work)
    end
    if !isnothing(trace)
        name=member ? "member_request" : "output_request"
        lock(trace.gate) do
            for (suffix,n) in (("",1),("_checks_ns",Int(authorized-start)),("_total_ns",Int(stop-start)),
                    ("_occurrences",length(request.site.reads)),("_ranges",t.probes),("_range_hits",t.hits),
                    ("_sorted_rows",t.sorted),("_column_rows",t.columns),
                    ("_range_bytes",t.encoded_bytes),("_materialized_rows",t.materialized))
                key=name*suffix
                trace.counters[key]=get(trace.counters,key,0)+n
            end
        end
    end
    if !isnothing(audit)
        result=member ? (;verdict=string(answer.verdict),answer.witness) :
            (;size=length(answer.rows),answer.enumerated,answer.domain_complete,answer.completion_ref)
        push!(audit,(;request.definition,request.context,instance=request.site.instance,arguments=request.site.args,
            occurrences=request.site.reads,route,result,work,total_ns=Int(stop-start),checks_ns=Int(authorized-start)))
    end
    return answer
end

function requested_relation_truth(compiled,evaluation,target;read_set=nothing,count_reads=nothing,
        caller=:certificate)
    start=time_ns()
    request=checked_relation_request(compiled,evaluation,:filter;target)
    authorized=time_ns()
    return with_relation_range_cost() do
        if caller!==:certificate
            caller in MEMBER_TRUTH_CONSUMERS || throw(ArgumentError("Unknown member consumer"))
            if isnothing(read_set) && isnothing(count_reads) && membership_route_live()
                return serve_member_query(compiled,evaluation,target,request,caller,start,authorized)
            end
        end
        service=active_member_service()
        if !isnothing(service) && membership_route_live()
            reason=!isnothing(count_reads) ? "operation_receipt" :
                !isnothing(read_set) ? "read_certificate" : "complete_proof"
            charge_member!(service,reason)
        end
        result=evaluate_prepared_relation(compiled,evaluation,:observation;read_set,count_reads)
        answer=relation_guard_answer(result,only(last(request.site.args)))
        record_relation_request!(request,:direct,answer,start,authorized)
    end
end
