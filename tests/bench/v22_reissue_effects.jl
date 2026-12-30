# Replay a failed effect seal using the historical Julia checkout and two
# independently attested Python workers. No dispatch, training or publication.
include("v22_issued_circuit.jl")

const EFFECT_CONFLICT = "Effect queries changed the frozen posterior or action predictions"

function settled_model(h)
    refs=T.circuit_blob(h.store,h.digest)["response_refs"]
    first=refs["circuit"]
    source=T.circuit_blob(h.store,first)
    id=source["id"]
    pointer=T.read_json(T.circuit_job_path(h.store,id))
    last=pointer["ref"]
    report=T.read_circuit_job(h.store,id)
    source["state"]=="continuation_required" && report["state"]=="settled" &&
        source["job"]==report["job"] && T.response_digest(report["job"])==id ||
        error("Expected completion of the original posterior")
    ref,journal=last,pointer["journal"]
    path=String[]
    while true
        ref in path && error("Cycle in circuit history")
        push!(path,ref)
        link=T.circuit_blob(h.store,journal)
        node=T.circuit_blob(h.store,ref)
        link["format"]=="circuit-job-history/v1" && link["ref"]==ref &&
            link["id"]==id==node["id"] && node["format"]=="circuit-job/v3" &&
            node["job"]==report["job"] || error("Changed circuit journal")
        ref==first && break
        journal,ref=link["prior"],link["previous_report"]
    end
    (;refs,report,last,history=reverse(path))
end

function sealed_menu(h,menu,memory,worker,command,change_process;expect_conflict=false)
    before_ref=h.entry.event["event_id"]
    context=T.relation_context(h.entry.observation)
    public_output_contract=h.session["cognitive_closure_version"]>=32 ? 2 : 1
    information_routing=h.session["information_route_version"]==1
    isempty(memory.design_cache) || error("Expected a fresh menu")
    designs=T.evaluate_circuit_designs(memory,h.state.relations,context,menu,worker;
        before_ref,public_output_contract,information_routing)
    gate=(groups=h.state.confirmations.seen,invalid=h.state.knowledge.dependencies.invalid)
    rows=map(menu.ranked) do item
        design=designs[T.action_key(item.action)]
        isempty(design.outside) && !isnothing(design.declared_model_information) &&
            all(m->get(m.forecast,"status","")=="supported",design.members) ||
            error("An incomplete design cannot witness an effect comparison")
        seal=try
            T.freeze_circuit_prediction(memory,h.state.relations,context,menu,item,worker,
                before_ref,command,designs;public_output_contract,change_process,response_gate=gate)
        catch err
            expect_conflict && err isa ErrorException && err.msg==EFFECT_CONFLICT || rethrow()
            nothing
        end
        isnothing(seal)==expect_conflict || error("Unexpected effect result")
        if !expect_conflict
            signed=T.parse_json(T.JSON.json(seal))
            pop!(signed,"digest")==T.response_digest(signed) || error("Invalid prediction seal")
            for (a,b) in zip(design.members,seal.members)
                a.id==b.id || error("Changed parameter member")
                original,expanded=copy(a.forecast),copy(b.forecast)
                old=pop!(original,"projections")
                new=pop!(expanded,"projections")
                isequal(original,expanded) && length(new)>length(old) && isequal(new[1:length(old)],old) &&
                    all(r->haskey(r,"partition"),new[length(old)+1:end]) ||
                    error("Effect projections changed the forecast or lost a partition")
            end
        end
        (;item.action,design,seal)
    end
    (;worker=worker.pin,scope=memory.scope,distinct=length(memory.design_cache),rows)
end

function reissue_effects(public_dir,digest,command,cap,original,proposed,output)
    ispath(output) && error("Output already exists")
    h=frozen_offer(public_dir,digest)
    before=h.entry.event["event_id"]
    m=settled_model(h)
    menu=mktempdir() do dir
        training=pinned_training(public_dir,h,dir)
        N=T.NativeActionCategory
        N.with_backend(N.contract(;path=cap);path=cap) do
            T.with_session_learning(h.session,false) do
                issued_menu(h,training)
            end
        end
    end
    T.ranking_input(menu.ranked)==original_ranking(h.store,command,before) ||
        error("Menu changed relative to the original before-action ranking")
    path=joinpath(public_dir,"agent.toml")
    config=TOML.parsefile(path)
    python=config["compute"]["circuit_python"]
    change_process=get(get(config["learning"],"circuit_policy",Dict()),"change_process",nothing)
    config_digest=T.content_hash_file(path)
    worker=T.ComputeWorker(`$python -I -B $original`;config_digest)
    memory=T.ResponseLearning()
    prior=try
        restored=T.restore_response_artifacts!(memory,h.store,h.state.relations,worker;
            refs=m.refs,change_process,resume_pending=false)
        restored.circuit==:restored && memory.circuit_ref==first(m.history) &&
            T.activate_circuit!(memory,h.store,m.report,m.last,h.state.relations,worker) ||
            error("Cannot restore the attested posterior")
        sealed_menu(h,menu,memory,worker,command,change_process;expect_conflict=true)
    finally
        close(worker)
    end
    worker=T.ComputeWorker(`$python -I -B $proposed`;config_digest)
    result=try
        # This is a fresh test job. Never attach a changed worker to a saved
        # identity or overwrite the archived job, member or prediction.
        worker.pin!=prior.worker || error("Expected a distinct query worker")
        job=merge(m.report["job"],Dict("worker_pin"=>worker.pin))
        report=merge(m.report,Dict("job"=>job,"id"=>T.response_digest(job)))
        report_json=T.JSON.json(report)
        model_ref=T.content_hash(report_json)
        T.activate_circuit!(memory,h.store,report,model_ref,h.state.relations,worker) ||
            error("Cannot activate candidate worker")
        current=sealed_menu(h,menu,memory,worker,command,change_process)
        prior.scope!=current.scope && prior.distinct==current.distinct || error("Changed query coverage")
        for (a,b) in zip(prior.rows,current.rows)
            all(k->isequal(getproperty(a.design,k),getproperty(b.design,k)),
                (:action,:conditions,:random,:targets,:context,:role,:reads,:before_ref)) ||
                error("Different evidence in the two menus")
        end
        (;format="frozen-query-replay/v1",digest,before,command,history=m.history,prior,current,
            model_ref,report_json)
    finally
        close(worker)
    end
    write(output,T.JSON.json(result))
    println(T.JSON.json((;digest,before,command,history=m.history,rows=length(prior.rows),
        prior.distinct,old=prior.worker,new=result.current.worker,output=T.content_hash_file(output))))
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)==7 || error("Expected PUBLIC MANIFEST COMMAND CAP ORIGINAL_LAUNCH PROPOSED_LAUNCH OUTPUT")
    reissue_effects(ARGS...)
end
