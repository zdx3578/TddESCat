# julia --project=julia/TddESCat tests/bench/v22_trial_archive.jl CAPTURES NEW_OUTPUT GAME:COMMAND ...
# Use the very same script with each source tree. Compare the result JSONs
# byte for byte. This isolates a local refit over pre-existing rules. Full
# settlement may also publish rules, schedule repairs and revise knowledge.
# COMMAND identifies the settled predecessor, including the initial RESET.
# The next checkpoint supplies only its observed trial and the reference
# count/versions printed for context. It supplies no new rule to the refit.
include(abspath("tests/bench/v21_program_rankings.jl"))
const N=T.NativeActionCategory
function panel(root,g,c)
    game=only(filter(d->startswith(d,g*"-"),readdir(root)))
    pub=joinpath(root,game,game,"public")
    journal=joinpath(pub,"learning","cognitive-journal")
    function retrieve(i)
        name=only(filter(d->endswith(d,"c"*lpad(i,9,"0")*"-settled.json"),readdir(journal)))
        digest=T.read_json(joinpath(journal,name))["manifest"]
        @show g i digest
        flush(stdout)
        frozen_offer(pub,digest)
    end
    h=retrieve(c)
    next=retrieve(c+1)
    trial=last(next.state.knowledge.trials)
    @assert trial.sample.before_id==h.entry.event["event_id"] && trial.sample.event_id==next.entry.event["event_id"]
    limits=T.mechanism_limits(T.load_run_config(abspath("config/v14_public25.toml")))
    a=TOML.parsefile(joinpath(pub,"agent.toml"))
    b=TOML.parsefile("config/v14_public25.toml")
    @assert a["search"]==b["search"]
    for key in ("policy_file","engine")
        @assert basename(pop!(a["learning"],key))==basename(pop!(b["learning"],key))
    end
    @assert a["learning"]==b["learning"]
    @show length(h.state.knowledge.active) length(h.state.knowledge.rules) length(next.state.knowledge.active) limits
    flush(stdout)
    (;h,trial,limits,after=next.entry.observation,reference=[T.active_id(m) for m in next.state.knowledge.active])
end
function assess(input,store)
    k=deepcopy(input.h.state.knowledge)
    trace=T.ExecutionTrace(store)
    reader=T.trial_component_reader()
    m=T.with_compression_run(store) do _
        Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            @timed T.update_trial_archive!(k,input.trial,input.h.entry.observation,input.after,input.limits,();
                     frozen=false,new_scene=false,frame_components=reader)
        end
    end
    Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
        T.report_trial_work!(reader)
    end
    if hasproperty(reader,:scenes)
        # Include referenced frame/group data in the upper bound. Exclude
        # this instrumentation from the measured archive operation.
        @show length(reader.scenes) Base.summarysize(reader.scenes)
    end
    outcomes=[(;id=r.rule.id,version=T.active_id(r),r.condition.support,r.condition.excluded,r.condition.unresolved,
               r.condition.feasible,r.condition.complete,r.condition.visited,r.counterexamples,r.unknown,
               reads=T.guard_branch_reads(r.condition), ports=T.port_versions(r)) for r in k.active]
    names=[T.active_id(r) for r in k.active]
    @show m.time m.bytes m.compile_time m.gctime length(names) (names==input.reference) trace.counters
    flush(stdout)
    outcomes
end
function replay(root,out,tag)
    g,c=split(tag,":")
    occursin(r"^[a-z0-9]+$",g) && occursin(r"^[0-9]+$",c) || error("Invalid game:command")
    path=joinpath(out,g*"-"*c*"-result.json")
    ispath(path) && error("Repeated archive trial")
    input=panel(root,g,parse(Int,c))
    store=T.RunStore(mktempdir(out;cleanup=false))
    T.with_session_learning(input.h.session,false) do
        a=assess(input,store)
        for pass in 1:3
            GC.gc()
            b=assess(input,store)
            @assert a==b
        end
        @show :verified T.semantic_hash(a)
        write(path,T.JSON.json(a))
    end
end
function main()
    length(ARGS)>=3 || error("Expected captures, new output and at least one game:command")
    mkdir(ARGS[2])
    for tag in ARGS[3:end]
        replay(ARGS[1],ARGS[2],tag)
    end
end
N.with_backend(main,N.contract())
