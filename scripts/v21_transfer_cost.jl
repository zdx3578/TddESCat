# Same finite workload as the semantic comparison. A warmup is retained
# separately from the four balanced rotations. Every subsequent arm starts with
# fresh task knowledge, an empty memo and its own evidence-derived generator.
function replay_arm(edits,knowledge,problems,arm)
    changed=arm in (3,4)
    trained=arm in (2,4)
    start=time_ns()
    producer=trained ? T.discover_cover_method(raw_trace.(knowledge)) : T.base_cover_search()
    acquired=time_ns()
    function reconstruct()
        m=learn_edit(edits).method
        rule=T.emit_deletion_rule(m,T.cover_reader())
        isnothing(rule) && error("No independently learned edit")
        return T.cover_generator(;solver=:learned,rule)
    end
    generator=changed ? reconstruct() : T.cover_generator()
    encoded=T.JSON.json(generator)
    T.response_digest(T.parse_json(encoded)["body"])==generator.definition || error("Generator round trip")
    installed=time_ns()
    results=map(problems) do p
        run=T.run_preservation(producer,p.needs,p.strategies;generator)
        q=run.proof
        q.status==:verified && q.solution.cover==T.preservation_problem(p.needs,p.strategies).cover ||
            error("Non-equivalent cost arm")
        return (;q.solution,q.work,q.executions)
    end
    solved=time_ns()
    # Re-read both original induction inputs once per pass. A recomputation
    # of the parent does not take the child, its selected columns or memo.
    rebuilt=changed ? reconstruct() : T.cover_generator()
    rebuilt.definition==generator.definition || error("Changed regeneration")
    completed=time_ns()
    return (;arm,definition=generator.definition,producer=producer.definition,
        task_ns=Int(acquired-start),install_ns=Int(installed-acquired),solve_ns=Int(solved-installed),
        rebuild_ns=Int(completed-solved),total_ns=Int(completed-start),definition_bytes=sizeof(encoded),results)
end

function measured_pass(edits,knowledge,problems,arm)
    stats=@timed replay_arm(edits,knowledge,problems,arm)
    # Hashing the measurement for independent verification is out of scope.
    r=stats.value
    return (;Base.structdiff(r,(;r.results))...,outputs=T.response_digest(r.results),
            allocated_bytes=stats.bytes,gc_ns=round(Int,stats.gctime*1e9))
end

function measured_rotations(edits,knowledge,problems)
    warmup=[measured_pass(edits,knowledge,problems,i) for i in 1:4]
    cycles=[[measured_pass(edits,knowledge,problems,i) for i in circshift(collect(1:4),-j)] for j in 0:3]
    return (;version=1,warmup,cycles)
end
