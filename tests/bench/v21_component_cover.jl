# Measure both methods in a single process, on disjoint contexts. Keep all
# paid source calls, with one physical result per distinct issued binding.
include("v21_member_terms.jl")

function component_arm(public,version,enabled)
    measured=@timed Base.ScopedValues.with(MT.JOIN_PAIR_PROTOCOL=>version,MT.COMPONENT_KEY_PROOFS=>enabled) do
        # Re-open the original receipts on each arm. Time the work from
        # public frame reconstruction to the second paid computation also
        # on its own: searching past dictionaries is an audit-only expense.
        store=MT.RunStore(public)
        seed,pairs=member_terms(public)
        handler=MT.restore_row_handler(seed["program"])
        dict=member_lexicon(public,pairs)
        run=@timed measure_member_inputs(store,pairs,handler,dict)
        (;run.value...,input_ns=MT.compression_ns(run),input_bytes=run.bytes,
            input_gc_ns=round(Int,1e9*run.gctime),input_compile_ns=MT.member_compile_ns(run))
    end
    return (;version,enabled,measured.value...,ns=MT.compression_ns(measured),measured.bytes,
        gc_ns=round(Int,1e9*measured.gctime),compile_ns=MT.member_compile_ns(measured))
end

function compare_component_cover(public,destination,start)
    ispath(destination) && error("Use a new destination")
    mkpath(destination)
    version=MT.join_pair_protocol(MT.read_json(joinpath(public,"learning","session.json")))
    costs=NamedTuple[]
    Base.cumulative_compile_timing(true)
    try
        for i in 1:6
            first=isodd(i) ? start : !start
            for enabled in (first,!first)
                packet=component_arm(public,version,enabled)
                file=string(i,enabled ? "-proof.json" : "-reference.json")
                save=@timed MT.atomic_json(joinpath(destination,file),packet)
                row=(;i,first,enabled,file,packet.ns,packet.compile_ns,packet.bytes,packet.gc_ns,
                    packet.input_ns,packet.input_bytes,packet.input_gc_ns,packet.input_compile_ns,
                    storage_ns=MT.compression_ns(save))
                push!(costs,row)
                println(row)
                flush(stdout)
            end
        end
    finally
        Base.cumulative_compile_timing(false)
    end
    MT.atomic_json(joinpath(destination,"index.json"),(;start,costs))
end

if abspath(PROGRAM_FILE)==abspath(@__FILE__)
    ARGS[3] in ("reference","proof") || error("Specify the first run")
    compare_component_cover(ARGS[1],ARGS[2],ARGS[3]=="proof")
end
