# Stop only workers opened by this audit. All training inputs are original public receipts.
include("v14_recorded_click_programs.jl")

function audit_numeric_restart(public,directory,host,limit)
    game,entries=confirmed_prefix(public,limit,T.read_json(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    mkdir(directory)
    store=T.RunStore(directory)
    agenda,memory=T.RelationAgenda(),T.ResponseLearning()
    for (before,after) in zip(entries,Iterators.drop(entries,1))
        if after.observation.action["id"]==0
            T.begin_relation_attempt!(agenda,nothing)
            continue
        end
        T.observe_relations!(agenda,before,after,T.observed_effects(before,after),nothing,NamedTuple[],nothing)
        T.observe_response!(memory,agenda)
    end
    worker()=begin
        w=T.ComputeWorker(T.native_compute_worker_command(host))
        T.declare_compute_backend!(w,"numeric-restart","cvc5",["train_circuit","sample_circuit"])
        w
    end
    active=worker()
    processes=Int[getpid(active.process)]
    refs=[T.relation_ref(r) for r in agenda.samples]
    try
        T.request_response_model!(memory,active,agenda,last(refs),length(refs);store)
        id=memory.pending.id
        interrupted=false
        while !istaskdone(memory.job)
            job=T.read_circuit_job(store,id)
            if any(m->haskey(m,"artifact") && m["status"]=="unfinished" && get(m,"completed_steps",0)>0,values(job["members"]))
                kill(active.process,Base.SIGKILL)
                interrupted=true
                break
            end
            sleep(0.005)
        end
        @assert interrupted
        wait(memory.job)
        T.collect_response_model!(memory,store,agenda)
        @assert id in memory.unfinished
        close(active)
        active=worker()
        push!(processes,getpid(active.process))
        T.run_circuit_job!(memory,store,active,id)
        wait(memory.job)
        T.collect_response_model!(memory,store,agenda)
        after=T.read_circuit_job(store,id)
        @assert any(m->get(m,"completed_steps",0)==after["job"]["fitting"]["steps"],values(after["members"]))
        before=Dict(k=>m["posterior"] for (k,m) in after["members"] if
            get(m,"parameter_status",nothing) in ("continuation_required","readaptation_required"))
        if !isempty(before)
            close(active)
            active=worker()
            push!(processes,getpid(active.process))
            T.run_circuit_job!(memory,store,active,id)
            wait(memory.job)
            T.collect_response_model!(memory,store,agenda)
            later=T.read_circuit_job(store,id)
            @assert all(k->later["members"][k]["posterior"]!=before[k],keys(before))
            for (key,previous) in before
                a,b=T.circuit_blob(store,previous),T.circuit_blob(store,later["members"][key]["posterior"])
                @assert a["target"]==b["target"] && a["contract"]==b["contract"]==after["job"]["posterior_contract"]
                if a["status"]=="readaptation_required"
                    @assert b["generation"]==a["generation"]+1 && last(b["history"])["chains"]==a["chains"]
                else
                    @assert b["generation"]==a["generation"]
                    @assert all(new["draws"][1:length(old["draws"])]==old["draws"]
                        for (old,new) in zip(a["chains"],b["chains"]))
                end
            end
        end
        @assert refs==T.relation_ref.(agenda.samples) && allunique(processes)
        T.atomic_json(joinpath(directory,"readback.json"),(;source=public,game,job=id,refs,processes,
            posterior_continuations=sort!(collect(keys(before))),mode="ordered_recorded_recomputation"))
    finally
        close(active)
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)==4 || error("ORIGINAL_PUBLIC NEW_DIRECTORY HOST_PYTHON ORDINARY_ACTIONS")
    audit_numeric_restart(abspath(ARGS[1]),abspath(ARGS[2]),abspath(ARGS[3]),parse(Int,ARGS[4]))
end
