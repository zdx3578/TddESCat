# Reconstruct each command's own conditions from the preceding settled graph.
# The later receipt is only a check on the reconstruction. Use the same
# solver revision as the saved graph and a separate output directory.
include("v21_program_rankings.jl")

function issued_menu(h,training)
    input=scoring_inputs(h,training)
    (;continuation,program_cursor,relation_policy_cursor,visual,confirmations)=h.state
    (;knowledge,obs,history,live,meters,evidence,coordinates)=input
    before=h.entry.event["event_id"]
    confirmation=T.repeat_confirmation_candidate!(confirmations,obs,before;history_cell=T.qualified_history_read(live))
    prefix=T.OnlineDriver.cursor_inputs(continuation,program_cursor,relation_policy_cursor)
    facts=T.OnlineDriver.controller_inputs(false,visual,prefix,confirmation,h.session,
        Dict("circuit_query"=>true),get(h.session,"recursive_discovery_version",0))
    services=T.OnlineDriver.public_tasks(obs.available_actions,facts)
    services.allow.circuit || error("No public circuit query in this service round")
    (;attempts,program_frontier,program_refutations,intervention_closure)=h.state
    suspended=(r.suspended for r in values(program_refutations) if
        hasproperty(r,:suspended) && !isnothing(r.suspended.repair))
    program_continuations=Iterators.flatten((values(program_frontier),suspended))
    programs_pending=!isempty(knowledge.programs)
    goal_versions=programs_pending && services.allow.producer ? T.GoalProducerAudit().ranked : nothing
    version=get(h.session,"effect_choice_rechecks_version",0)
    T.next_effect_definition_prefix!()
    T.ranked_public_actions(knowledge,obs,history,attempts,coordinates;
        evidence...,scalar_work_version=h.session["scalar_work_version"],
        meter_activation=h.session["meter_activation_version"],goal_versions,guard_source=input.guard,
        state_history=live,composing=false,programs_pending,program_cursor,meters,
        object_probes=services.allow.objects,regions=knowledge.receipt,program_continuations,
        include_program_starts=true,observe_unseen_outputs=true,trace_effect_choices=true,
        complete_effect_choices=version>=2,
        compare_residual_omissions=get(h.session,"residual_omission_contract",0) in (2,3,4),
        committed_effect_refits=version>=3 ? intervention_closure.verdicts : nothing,
        required_action=isnothing(confirmation) ? nothing : confirmation.action)
end

function original_ranking(store,command,before)
    path=T.store_path(store,"learning","execution.jsonl")
    found=nothing
    for line in eachline(path)
        occursin(command,line) || continue
        row=T.parse_json(line)
        row["command"]==command && row["stage"]=="spatial" || continue
        row["before"]==before && isnothing(found) || error("Ambiguous dispatch for this menu")
        found=row["member_projection"]["ranking"]
    end
    isnothing(found) && error("No before-action menu")
    found
end

function issued_conditions(h,menu,command)
    occursin(r"^c[0-9]{9}$",command) || error("Invalid command identity")
    before=h.entry.event["event_id"]
    T.ranking_input(menu.ranked)==original_ranking(h.store,command,before) ||
        error("Reopened menu differs from the original before-action ranking")
    path=T.store_path(h.store,"decisions",command*".json")
    raw=T.read_json(path)
    q=copy(raw["circuit_prediction"])
    seal=pop!(q,"digest")
    T.response_digest(q)==seal && q["format"]=="circuit-prediction/v3" &&
        q["provenance"]=="live_decision" && q["command"]==command &&
        raw["action"]==q["action"] && raw["before_ref"]==q["before_ref"]==before ||
        error("Changed circuit prediction or predecessor")
    original=[r["action"] for r in raw["candidates"]]
    getproperty.(menu.ranked,:action)==original && allunique(original) ||
        error("Final action order differs from the one used by the circuit")
    selected=only(findall(==(q["action"]),original))
    bound=T.circuit_blob(h.store,q["model_ref"])
    job=bound["job"]
    job["schema_digest"]==q["schema_digest"] && job["posterior_contract"]==q["posterior_contract"] ||
        error("Changed model schema")
    schema=[T.response_variable(v["kind"],v["id"],v["domain"];phase=v["phase"]) for v in job["schema"]]
    context=T.relation_context(h.entry.observation)
    context==q["context"] || error("Changed context")
    rows=map(menu.ranked) do item
        d=T.circuit_design_input((;schema),h.state.relations,context,item,menu.groups,())
        isempty(d.outside) || error("An out-of-domain command is absent from the paid batch")
        (;d.action,d.conditions,d.random,d.role,d.history_definition,d.history_value,reads=T.response_digest(d.reads))
    end
    row=rows[selected]
    isequal(row.conditions,q["conditions"]) && isequal(row.random,q["random"]) &&
        row.reads==T.response_digest(q["reads"]) || error("Changed issued evidence")
    metadata=(;command,before_ref=before,decision=T.content_hash_file(path),source_manifest=h.digest,
              model_ref=q["model_ref"],schema_digest=q["schema_digest"],seal,selected,rows)
    (;metadata...,digest=T.response_digest(metadata))
end

function extract_issued_conditions(public_dir,digest,command,cap,output)
    ispath(output) && error("Output already exists")
    h=frozen_offer(public_dir,digest)
    result=mktempdir() do dir
        training=pinned_training(public_dir,h,dir)
        N=T.NativeActionCategory
        N.with_backend(N.contract(;path=cap);path=cap) do
            T.with_session_learning(h.session,false) do
                issued_conditions(h,issued_menu(h,training),command)
            end
        end
    end
    write(output,T.JSON.json(result))
    println(T.JSON.json((;command,rows=length(result.rows),result.selected,result.digest)))
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)==5 || error("Expected PUBLIC SETTLED_MANIFEST COMMAND ACTION_CATEGORY_TOML OUTPUT")
    extract_issued_conditions(ARGS...)
end
