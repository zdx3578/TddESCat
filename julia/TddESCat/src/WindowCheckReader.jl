# Checks are atomically published and never edited in place. These two
# consumers require different columns of the same sealed JSON object.
const WINDOW_FEEDBACK_FIELDS=Set(("event_ref","preservation_comparison","operator_judgment",
    "window_comparisons","window_construction_feedback","window_history_feedback",
    "window_preservation_feedback"))

const WINDOW_DIAGNOSIS_FIELDS=Set(("event_ref","public_relation_feedback","coverage",
    "control_qualifications","role_control_withdrawals","question_settlement","discovery_offers",
    "discovery_obligations","discovery_sources","generation_withdrawals","action_category",
    "abstract_query_obligations","action_object_unit","control_components","control_followup",
    "self_assessment","operator_judgment","effect_query_checks","scoped_settlement","unclaimed",
    "policy","history_prediction_feedback","window_history_wait","window_construction_feedback"))

# JSON.jl 1.13.4 returns the next byte position from its object and array
# walkers. Only return a cursor when the entire child has been visited.
# Never turn a query count into a fabricated vector of query results.
function project_window_check(bytes,fields)
    root=JSON.lazy(bytes;allownan=false)
    check=Dict{String,Any}()
    count=Ref{Union{Nothing,Int}}(nothing)
    pos=JSON.applyobject(root) do name,value
        key=String(name)
        key in fields || return nothing
        if key=="effect_query_checks"
            count[]=nothing
            if JSON.gettype(value)==JSON.JSONTypes.ARRAY
                delete!(check,key)
                count[]=0
                return JSON.applyarray(value) do i,_
                    count[]=i
                    return nothing
                end
            end
            # A compact table still requires all slot, template and digest checks.
        end
        check[key]=JSON.parse(value;dicttype=Dict{String,Any})
        return nothing
    end
    JSON.checkendpos(root,Any,pos)
    return (;check,answer_count=count[])
end

function read_window_check(path,expected,fields)
    open(path,"r") do io
        n=filesize(io)
        # Do not reserve a whole checkpoint in the Julia heap. Small records
        # fit in a single read and do not need a file mapping.
        mapped=n>64*1024
        bytes=mapped ? Mmap.mmap(io,Vector{UInt8},(n,);grow=false,shared=false) : read(io)
        try
            content_hash(bytes)==expected || error("Changed window receipt")
            return project_window_check(bytes,fields)
        finally
            # All surviving fields are owned JSON values. On Julia 1.12 Mmap
            # attaches the unmap finalizer to the underlying Memory object.
            mapped && finalize(bytes.ref.mem)
        end
    end
end
