# The paired operation is just the first request for the remaining proven
# definition identifiers. It does not read or grant qualifications, restore
# unrelated columns, or predict an outcome for an action we did not take.
const COUNT_PAIR_VERSION = 1

function capture_count_definitions!(records,data,ids,offset)
    started=time_ns()
    delivered=ids[offset+1:end]
    source=(;data.definition_head,data.anchors,data.branches,data.encodings)
    records[data.work]=(;source,output=semantic_hash(delivered),n=length(delivered),
        elapsed_ns=data.work["definition_ns"],capture_ns=Int(time_ns()-started))
    return ids
end

# Use the same identifier encoder on both paths. The control eagerly
# generates both semantics even on unresolved branches and the first anchor.
# The consumer only requests the supplemental proven identifiers.
function complete_count_ids!(ids,source)
    start=time_ns()
    n=0
    for branch in Iterators.flatten((source.anchors,source.branches))
        prefix=query_hash_prefix(source.definition_head,branch.bytes,",")
        for (i,expression) in enumerate(source.encodings)
            both=effect_definition_pair(prefix,expression)
            n+=2
            if branch.truth===proven && !(branch.index==1 && i==1)
                push!(ids,both...)
            end
        end
    end
    return n,Int(time_ns()-start)
end

function replay_count_ids(source,full)
    ids=String[]
    if full
        n,elapsed_ns=complete_count_ids!(ids,source)
    else
        # No reference to either the live definition cache or the eager arm.
        start=time_ns()
        work=Dict("definition_reads"=>0,"definition_ns"=>0)
        definitions=Dict{Int,Vector{NTuple{2,String}}}()
        append_count_pairs!(ids,merge(source,(;work,definitions)),start)
        n,elapsed_ns=work["definition_reads"],work["definition_ns"]
    end
    return (;generated=n,elapsed_ns,output=semantic_hash(ids))
end

function compare_count_ids(record,reader,group,position,inputs)
    started=time_ns()
    source=record.source
    branches=sort!([source.anchors;source.branches];by=b->b.index)
    length(branches)==group.demand.guards && length(source.anchors)==2 &&
        2length(source.encodings)*length(branches)==group.active && group.withdrawn==0 ||
        error("Ineligible count comparison changed its active identities")
    # Preserve the exact ordered wire inputs, not the full product of identifiers.
    input=(;head=source.definition_head,
        predicates=[(;guard=String(copy(b.bytes)),truth=string(b.truth)) for b in branches],
        expressions=String[String(copy(bytes)) for bytes in source.encodings])
    key=semantic_hash(input)
    get!(inputs,key,input)
    # Alternate the order to expose warm-up bias. Time outside the two
    # kernels belongs to the diagnostic, not to either implementation.
    eager_first=isodd(position)
    first=replay_count_ids(source,eager_first)
    second=replay_count_ids(source,!eager_first)
    eager,sparse=eager_first ? (first,second) : (second,first)
    record.n==sparse.generated==group.demand.partition["definition_reads"] &&
        record.output==sparse.output && eager.generated==group.active ||
        error("Sparse count replay does not reproduce the actual definition read")
    delivery(arm)=(;input=key,reader,answers=arm.output,claims=record.n,sources=key,
        withdrawals=group.withdrawn,arm.elapsed_ns,maintenance_ns=nothing)
    comparison=compare_count_deliveries(delivery(eager),delivery(sparse))
    comparison.equivalent===true || error("Eager count comparison lost a requested identity")
    return (;position,input=key,eager_first,observed=(;record.n,record.output,record.elapsed_ns,record.capture_ns),
        eager,sparse,comparison,monitoring_ns=Int(time_ns()-started))
end
