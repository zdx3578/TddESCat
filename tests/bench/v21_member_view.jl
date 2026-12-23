# Compare demand and a direct reference on one physical public snapshot.
# Only receiver-local buffers and postings are writable. The tally exposes
# cold-start costs and queries whose first lookup changes under deepcopy.
include("v21_demand_replay.jl")

function price_projection(compiled,e,req,target,handler,ordinal,order,phase,projected_first)
    function full()
        base=T.member_reference_clone(e)
        return T.compare_member_methods(compiled,T.member_reference_clone(e),base,target,handler;
            group="frozen",order,demand_first=isodd(ordinal))
    end
    function projected()
        T.member_pair_trial(compiled,e,req,target,handler,"frozen",order,:effect_condition,isodd(ordinal))
    end
    function measure(f)
        sample=@timed f()
        return sample.value,(;ns=T.compression_ns(sample),sample.bytes,compile_ns=T.member_compile_ns(sample))
    end
    if !projected_first
        (expected,standard)=measure(full)
        (new,view)=measure(projected)
    else
        (new,view)=measure(projected)
        (expected,standard)=measure(full)
    end
    a=new.measurement
    @assert a.status==expected.status==:measured && a.row.features==expected.row.features
    for arm in (:direct,:pull)
        before=getproperty(expected,arm)
        after=getproperty(a,arm)
        @assert before.result==after.result && before.work==after.work
    end
    witness=expected.pull.result.witness
    first_changed=any(req.context.rights) do name
        rows=e.atoms[name].rows
        !isempty(rows) && first(rows)!=first(deepcopy(rows))
    end
    return (;ordinal,phase,projected_first,first_changed,standard,view,rights=req.context.rights,features=a.row.features,
        new.costs,a.pull,a.direct,witness,verdict=a.pull.result.verdict)
end

function verify_projection(public,source,learned,out;reverse=false)
    !ispath(out) || error("Output exists")
    store=T.RunStore(public)
    origin=T.content_hash_file(source)
    trained=T.read_json(learned)
    @assert trained["source"]==origin
    handler=T.restore_row_handler(trained["evidence"]["program"])
    rows=NamedTuple[]
    Base.cumulative_compile_timing(true)
    for (i,c) in enumerate(T.read_json(source)["cases"])
        problem=path_problem(store,c)
        ctx=problem.setup()
        empty!(ctx.env.postings)
        target=c["subject"]
        compiled=problem.compiled
        for (k,stage) in enumerate(c["stages"])
            read=deepcopy(ctx)
            retire!(read,stage["cut"])
            e=read.env
            req=T.checked_relation_request(compiled,e,:filter;target)
            for phase in ("cold","retained")
                phase=="retained" && T.requested_relation_truth(compiled,e,target)
                key=(n=length(e.witnesses),cache=length(e.expressions),postings=length(e.postings))
                # Counterbalance the outer fork as well as its inner price probes.
                first=xor(isodd(i+k+Int(phase=="retained")),reverse)
                row=price_projection(compiled,e,req,target,handler,length(rows)+1,k,phase,first)
                @assert key==(n=length(e.witnesses),cache=length(e.expressions),postings=length(e.postings))
                push!(rows,(;event=c["event"],request=c["request"],target,stage=stage["stage"],row...))
            end
        end
        i%10==0 && (println("checked ",i);flush(stdout))
    end
    Base.cumulative_compile_timing(false)
    T.atomic_json(out,(;origin,handler.program.definition,reverse,rows))
end

if abspath(PROGRAM_FILE)==abspath(@__FILE__)
    reverse=first(ARGS)=="--reverse"
    verify_projection(ARGS[1+reverse:end]...;reverse)
end
