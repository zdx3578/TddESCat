# The demand interpreter never writes a fact table, an index column or a
# posted row. Only its cursor and derived witnesses are mutable. A trial
# borrows the already authorized rows during one synchronous call. Nothing
# in a generated handler is a Julia callback or can retain the view.
mutable struct MemberPremises
    owner::Task
    target::RelationEvaluation
    source::Union{Nothing,Dict{String,Any}}
    loaded::Set{String}
    headers::Vector{String}
end
const MEMBER_PREMISES=Base.ScopedValues.ScopedValue{Union{Nothing,MemberPremises}}(nothing)

function materialize_member_premise!(host::MemberPremises,ref)
    current_task()===host.owner || error("A trial premise escaped its task")
    isnothing(host.source) && error("Expired membership trial")
    ref in host.loaded && return ref
    node=host.source[ref]
    node["scope"]==host.headers && all(k->get(host.target.sequence_by_event,k,host.target.cutoff)<host.target.cutoff,
        node["event_reads"]) || error("Foreign or late trial premise")
    # Even an identical borrowed completion may be very large. Only
    # compare payloads on an actual collision, never on the first read.
    if haskey(host.target.witnesses,ref)
        host.target.witnesses[ref]==node || error("Trial witness identity collision")
    else
        host.target.witnesses[ref]=node["kind"]=="finite_domain" ? copy(node) : deepcopy(node)
    end
    push!(host.loaded,ref)
    for parent in node["parents"]
        materialize_member_premise!(host,parent)
    end
    return ref
end

function read_trial_premise!(e,ref)
    host=MEMBER_PREMISES[]
    (isnothing(host) || host.target!==e) && return ref
    return materialize_member_premise!(host,ref)
end

function open_member_trial(e,request)
    context=request.context
    request.definition==MEMBER_RELATION_INTERFACE.definition &&
        Tuple(sort!(unique(String[request.site.reads...])))==context.rights &&
        Tuple(scope_identity(e.scope))==context.scope && e.cutoff==context.cutoff &&
        relation_slot_identity(e)==context.binding && e.scope.phase=="before" ||
        error("Unbound membership trial")
    probe=RelationEvaluation(e.scope,copy(e.sequence_by_event),e.cutoff;slot=e.slot,role_slots=e.role_slots)
    union!(probe.withdrawn,e.withdrawn)
    host=MemberPremises(current_task(),probe,e.witnesses,Set{String}(),scope_identity(e.scope))
    # No materialized expressions, unrelated postings, count summaries
    # or dependency subscribers are consulted by an ephemeral pull.
    for key in context.rights
        t=get(e.atoms,key,nothing)
        isnothing(t) && continue
        t.scope==e.scope && t.role===:observation || error("Invalid trial atom")
        probe.atoms[key]=t
        index=get(e.postings,t,nothing)
        if !isnothing(index)
            probe.postings[t]=RelationPostings(index.rows,index.columns,Dict{Tuple,NamedTuple}())
        end
        isnothing(t.completion_ref) || materialize_member_premise!(host,t.completion_ref)
    end
    COMPONENT_KEY_PROOFS[] && project_component_keys!(probe,e)
    # A derived cut can disable the whole demand. This check must survive
    # projection even when the affected atom was not in the request.
    for id in e.withdrawn
        haskey(e.sequence_by_event,id) || materialize_member_premise!(host,id)
    end
    return host
end

function close_member_trial!(host)
    current_task()===host.owner || error("Foreign trial release")
    isnothing(host.source) && error("Expired membership trial")
    host.source=nothing
    empty!(host.loaded)
    empty!(host.target.postings)
    empty!(host.target.atoms)
    delete!(host.target.count_workspace,:component_keys)
    empty!(host.target.witnesses)
    return nothing
end

# Julia's deepcopy reinserts Dict{Tuple,String} entries and may change
# the first row of a cold scan. Rows are closed values, so keep the same
# slot order while independently copying all mutable index/cache state.
function member_reference_clone(e)
    seen=IdDict{Any,Any}()
    for table in values(e.atoms)
        get!(seen,table.rows) do
            copy(table.rows)
        end
    end
    return Base.deepcopy_internal(e,seen)::RelationEvaluation
end

member_compile_ns(t)=round(Int,1e9*t.compile_time)
function member_pair_trial(compiled,e,request,target,handler,group,order,caller,first;revision=false)
    request==checked_relation_request(compiled,e,:filter;target) || error("Wrong trial request")
    reference=@timed member_reference_clone(e)
    view=@timed open_member_trial(e,request)
    host=view.value
    try
        measurement=Base.ScopedValues.with(MEMBER_PREMISES=>host) do
            compare_member_methods(compiled,reference.value,host.target,target,handler;
                group,order,caller,demand_first=first)
        end
        costs=(;version=1,atoms=length(e.atoms),reachable=length(host.target.atoms),
            available=length(e.witnesses),loaded=length(host.loaded),retained=length(e.expressions),
            full_ns=compression_ns(reference),full_bytes=reference.bytes,full_compile_ns=member_compile_ns(reference),
            view_ns=compression_ns(view),view_bytes=view.bytes,view_compile_ns=member_compile_ns(view))
        if revision
            # The view contains only the authorized atoms, even if the
            # unprojected context has many other large relations.
            input_size=sum(t->length(t.rows),values(host.target.atoms);init=0)
            return (;measurement,costs,input_size)
        end
        return (;measurement,costs)
    finally
        close_member_trial!(host)
    end
end
