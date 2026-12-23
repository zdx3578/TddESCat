# Additional public-frame questions. Original command receipts stay read only.
include("v21_demand_replay.jl")

function checked_distinct_read(store,c,handler,ordinal,unfiltered)
    setup=path_problem(store,c).setup()
    empty!(setup.env.postings)
    target=c["subject"]
    records=NamedTuple[]
    filters=unfiltered ? (c["pigment"],nothing) : (c["pigment"],)
    for pigment in filters, expected in (0,1)
        signature=Dict{String,Any}("schema_version"=>3,"operators"=>Dict{String,Any}[],"sorts"=>Dict{String,Any}[])
        query=T.relation_condition!(signature,c["connectivity"],pigment;neighbor_count=expected)
        compiled=T.prepare_relation_query(query.term,signature;slots=["SceneBefore"])
        family=T.member_family(compiled)
        !isnothing(family) || error("Unrecognized aggregate consumer")
        observations=NamedTuple[]
        for (order,stage) in enumerate(c["stages"])
            env=deepcopy(setup)
            retire!(env,stage["cut"])
            a,b,d=deepcopy(env.env),deepcopy(env.env),deepcopy(env.env)
            cold=trial_arm(compiled,a,b,target,handler,isodd(ordinal+order+expected))
            hot=trial_arm(compiled,a,b,target,handler,!cold.candidate_first)
            (cold.reply,cold.roots)==(hot.reply,hot.roots) || error("Unstable membership")
            repeat=execute_pull(compiled,d,target,handler;pause=true)
            demand_evidence(d,repeat.result)==cold.roots && repeat.result.reply==cold.reply &&
                repeat.work.probes==cold.pull.probes && repeat.work.counts==cold.pull.counts ||
                error("Count changed after suspension")
            after=T.advance_relation_demand!(repeat.job,d,1)
            after.status==:already_delivered && after.work==repeat.work || error("Count delivered twice")
            push!(observations,(;stage=stage["stage"],cold,hot,resumed=repeat.work.waits))
        end
        push!(records,(;pigment,expected,family,observations))
    end
    return (;request=c["request"],event=c["event"],target,records)
end

function check_public_counts(public,cases,learned,out)
    !ispath(out) || error("Output exists")
    source=T.content_hash_file(cases)
    record=T.read_json(learned)
    source==record["source"] || error("Different training corpus")
    handler=T.restore_row_handler(record["evidence"]["program"])
    store=T.RunStore(public)
    results=NamedTuple[]
    seen=Set{Tuple}()
    for (i,c) in enumerate(T.read_json(cases)["cases"])
        # Ask about all neighbours once per observed subject, before reusing
        # that subject with other pigments. Preserve the first original cut.
        key=(c["event"],c["connectivity"],c["subject"])
        push!(results,checked_distinct_read(store,c,handler,i,key ∉ seen))
        push!(seen,key)
        if i%10==0
            println("verified ",i)
            flush(stdout)
        end
    end
    T.atomic_json(out,(;source,handler.program.definition,results))
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && check_public_counts(ARGS...)
