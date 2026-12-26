# Reissue the three control policies with the live numeric service,
# before reading any later reply. Keep the evidence of every dispatch.
module LiveBindingReplay
using TddESCat, CodecZlib
include("v21_shared_bindings.jl")
const N=TddESCat.NativeActionCategory

function dispatch(args...)
    N.begin_dispatch!()
    offer=SharedBindingExperiment.proposal(args...)
    merge(offer,(;category=N.certificate()))
end

function replay(root,sources)
    native=N.contract()
    isnothing(native) && error("Native category service required")
    mkdir(root)
    worker=TddESCat.ComputeWorker(Cmd([joinpath(@__DIR__,"../../target/release/factor-kernel")]))
    try
        TddESCat.declare_compute_backend!(worker,"factor_kernel","atddc",["common_experiment"])
        N.with_backend(native) do
            for (i,source) in pairs(sources)
                emit=GzipCompressorStream(open(joinpath(root,"offers-$i.jsonl.gz"),"w"))
                try
                    n=SharedBindingExperiment.evaluate(source,emit,worker,N.binding_proof;dispatch)
                    println(i," ",n," ",SharedBindingExperiment.digest(source))
                    flush(stdout)
                finally
                    close(emit)
                end
            end
        end
    finally
        close(worker)
    end
    TddESCat.atomic_json(joinpath(root,"session.json"),(;native_action_category=native,
        common_action_version=TddESCat.COMMON_ACTION_VERSION))
end
end
if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)>1 || error("Expected a new directory and public logs")
    LiveBindingReplay.replay(first(ARGS),ARGS[2:end])
end
