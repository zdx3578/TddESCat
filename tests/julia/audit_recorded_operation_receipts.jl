# Re-execute finite queries on authentic original observations. This output
# belongs to the named replay directory and cannot qualify a live dispatch.
include("audit_partial_public_queries.jl")

function replay_operations(public,out,limit;worker=nothing,full=false)
    game=pinned_source(public)
    isdir(out) && !isempty(readdir(out)) && error("A fresh replay output directory is required")
    mkpath(out)
    entries=NamedTuple[]
    each_receipt(e->push!(entries,e),public,limit)
    previous=nothing
    meters=T.MeterContext()
    history=Int[]
    indexes=Dict{Any,T.AssociationIndex}()
    query_events=String[]
    answers=NamedTuple[]
    for entry in entries
        if isnothing(previous) || entry.observation.action["id"]==0 || T.trial_domain(previous.observation)!=T.trial_domain(entry.observation)
            previous=entry
            T.meter_context!(meters,entry.observation)
            empty!(history)
            continue
        end
        sample=T.motion_example(previous,entry;history)
        effect=T.observed_effects(previous,entry;meters)
        groups=T.public_components(sample.before)
        capture=T.OperationReceipts((;store=T.RunStore(out),before_ref=sample.event_id),ReentrantLock(),Dict(),Set())
        Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
            for part in effect.effects
                part.family in (:pigment,:translation) && !isempty(part.before) && part.before in groups || continue
                T.local_output_observed(effect,part) || continue
                binding=T.MotionBinding(part.before,T.anchor(part.before))
                measured=T.AssociationExample(sample,binding,T.proven)
                owner=get!(T.AssociationIndex,indexes,(sample.action,part.family,Tuple(part.values)))
                T.index_association!(owner,measured)
                found=T.recall_associations(owner,measured)
                any(x->x.sample.event_id==sample.event_id,found) || error("Observed local effect was dropped by recall")
                input=T.observed_relation_context(sample.before,binding,sample.before_id)
                signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"observed-guard-v1",
                    "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
                for c in unique(vec(sample.before))
                    condition=T.relation_condition!(signature,4,Int(c))
                    answer=T.relation_truth(condition.term,signature,input,4)
                    full && push!(answers,(;event=sample.event_id,before=sample.before_id,color=Int(c),
                        expression=T.render_term(condition.term),result=string(answer)))
                end
                if !isnothing(worker)
                    colors=unique(vec(sample.before))
                    affected=unique(c for (_,_,c) in part.before)
                    domain=T.finite_encoding((colors,))
                    result=T.factor_membership_proof!(worker,sample.event_id,domain,
                        [(c,) for c in affected],[(c,) for c in colors])
                    T.compute_has_value(result) && result.value["entailed"] ||
                        error("Bound public pigments disappeared from the complete pre-action frame")
                end
                (isempty(query_events) || last(query_events)!=sample.event_id) && push!(query_events,sample.event_id)
                full || break
            end
        end
        previous=entry
        push!(history,sample.action)
        T.meter_context!(meters,entry.observation)
        !full && length(query_events)>=4 && break
    end
    dirs=joinpath(out,"learning","operations")
    @assert !isempty(query_events) && isdir(dirs)
    report=(;game,original=public,sequence=Dict(e.event["event_id"]=>e.event["sequence"] for e in entries),
        receipts=query_events,operations=length(readdir(dirs)),full,query_count=length(answers),
        semantic_sha256=full ? T.semantic_hash(answers) : nothing)
    T.atomic_json(joinpath(out,"replayed-operations.json"),report)
    return (;game,receipts=query_events,operations=report.operations)
end

full="--full" in ARGS
args=filter(!=("--full"),ARGS)
length(args) in (3,4) || error("MAX_COMMANDS ORIGINAL_PUBLIC FRESH_REPLAY_DIRECTORY [NATIVE_FACTOR_KERNEL] [--full]")
worker=length(args)==4 ? T.ComputeWorker(Cmd([abspath(args[4])])) : nothing
try
    public,out,limit=abspath(args[2]),abspath(args[3]),parse(Int,args[1])
    report=full ? T.with_compression_run(_ -> replay_operations(public,out,limit;worker,full),T.RunStore(out)) :
        replay_operations(public,out,limit;worker,full)
    println(T.JSON.json(report))
finally
    isnothing(worker) || close(worker)
end
