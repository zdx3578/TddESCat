using Test, TddESCat
const Change = TddESCat

@testset "Configured change prior follows the frozen command and its original receipt" begin
    T=Change
    action=Dict("id"=>1)
    targets=[Dict("kind"=>"response","id"=>"public-action-response","domain"=>[0,1],"phase"=>"receipt"),
        Dict("kind"=>"effect","id"=>"count-fixture","domain"=>["i0;","i1;"],"phase"=>"receipt")]
    artifact=NamedTuple[]
    regular=(log.([0.2,0.6,0.1,0.1]),log.([0.6,0.2,0.15,0.05]))
    frozen_wire(x)=T.parse_json(T.JSON.json(x))

    function evaluate(name,probability;forecasts=regular,weights=[0.8,0.2],reset_prior=[0.5,0.5],measured=1,prior_receipt=true)
        process=isnothing(probability) ? nothing : Dict("kind"=>"reset_prospective_structure_scores","probability"=>probability)
        mktempdir() do folder
            store=T.RunStore(folder)
            memory,agenda=T.ResponseLearning(),T.RelationAgenda()
            function receipt(sequence,previous,id)
                payload=(;game_id="change-fixture",guid="fixture-guid",state="NOT_FINISHED",levels_completed=0,
                    win_levels=1,action_input=(;id),available_actions=[1],frame=[[[0,0],[0,0]]])
                raw=Vector{UInt8}(codeunits(T.JSON.json(payload)))
                body=T.JSON.json((;game_id=payload.game_id,guid=payload.guid))
                record=Dict("sequence"=>sequence,"command_id"=>T.command_id(sequence),"before_ref"=>previous,
                    "kind"=>iszero(id) ? "reset" : "action","path"=>iszero(id) ? T.RESET_ROUTE : "/api/cmd/ACTION1",
                    "request_body"=>body,"request_sha256"=>T.content_hash(body),"expected_game_id"=>payload.game_id,
                    "expected_guid"=>payload.guid,"http_status"=>200,"response_blob"=>T.write_blob(store,raw),
                    "prediction_ref"=>nothing)
                return T.finalize_receipt(store,record,T.decode_receipt(record,raw))
            end
            reset=receipt(1,nothing,0)["event_id"]
            before=receipt(2,reset,1)["event_id"]
            event=receipt(3,before,1)
            ref=event["event_id"]
            members=map(eachindex(weights)) do i
                id=string(i)
                logs=forecasts[i]
                forecast=Dict("status"=>"supported","log_probabilities"=>logs,"structural_support"=>map(!isnothing,logs),
                    "probabilities"=>[isnothing(v) ? 0.0 : exp(v) for v in logs])
                (;id,weight=weights[i],log_weight=log(weights[i]),weight_status="supported",forecast,
                    posterior_ref=id*"-posterior",parameters=id*"-point",parameter_checkpoint=id*"-posterior")
            end
            job=Dict("format"=>"frozen-response-fit/v4","schema"=>targets,"schema_digest"=>T.response_digest(targets),
                "targets"=>[1,2],"posterior_contract"=>T.response_posterior_contract(targets),
                "baseline"=>fill(0.25,4),"construction_events"=>String[],
                "structures"=>[Dict("identity"=>m.id,"prior"=>reset_prior[i]) for (i,m) in enumerate(members)])
            published=Dict("id"=>T.response_digest(job),"job"=>job,"members"=>Dict(m.id=>
                Dict("parameters"=>m.parameters,"posterior"=>m.posterior_ref,"parameter_status"=>"qualified") for m in members))
            model_ref=T.save_circuit_blob(store,published)
            memory.ensemble=(;job)
            memory.scope="fixture-scope"
            claim=(;before_ref=before,action,window=:final,phase=-1,guard="proven",holds=true,channel="count-fixture",
                definition="visible-count",definition_version="v1",query_ref=before*"-count",value=1,reads=[before])
            item=(;action,forecasts=[(;claims=[claim])])
            decision=(;ranked=[item],groups=[])
            inpt=T.circuit_design_input(memory,agenda,"ctx",item,decision.groups,())
            design=(;inpt...,before_ref=before,scope=memory.scope,stratum="stratum",weight_version="weights",
                weight_events=prior_receipt ? [before] : String[],model_ref,schema_digest=job["schema_digest"],targets,members,
                baseline=job["baseline"],posterior_contract=job["posterior_contract"],declared_model_information=nothing)
            ticket=T.freeze_circuit_prediction(memory,agenda,"ctx",decision,item,nothing,before,event["command_ref"],
                Dict(T.action_key(action)=>design);change_process=process)
            sealed=frozen_wire(ticket)
            effects=T.PublicEffects(ref,before,action,0,1,T.LocalEffect[],T.Pixel[],String[],Dict{String,Any}(),
                true,0,T.MeterBinding[],String[])
            push!(agenda.samples,T.RelationSample(effects,0,1,"ctx","ctx","response",0,1,
                "NOT_FINISHED",false,true,[1],nothing,nothing,nothing,NamedTuple[]))
            checks=isnothing(measured) ? NamedTuple[] : [(;event=ref,claim.definition,claim.channel,actual=measured)]
            if !isnothing(process)
                altered=deepcopy(sealed)
                altered["change_rate"]["probability"]=probability==0 ? 1.0 : 0.0
                delete!(altered,"digest")
                altered["digest"]=T.response_digest(altered)
                @test_throws ErrorException T.settle_circuit_prediction!(memory,store,altered,agenda;
                    event,declarations=item.forecasts,checks,change_process=process)
            end
            if name=="rate-0.25"
                altered=deepcopy(sealed)
                delete!(altered,"variational_contract")
                delete!(altered,"digest")
                altered["digest"]=T.response_digest(altered)
                @test_throws ErrorException T.settle_circuit_prediction!(memory,store,altered,agenda;
                    event,declarations=item.forecasts,checks,change_process=process)
            end
            feedback=T.settle_circuit_prediction!(memory,store,ticket,agenda;
                event,declarations=item.forecasts,checks,change_process=process)
            T.atomic_json(T.store_path(store,"decisions",event["command_ref"]*".json"),(;circuit_prediction=ticket))
            restored=T.ResponseLearning()
            refs=(;memory.evaluation_refs)
            T.restore_circuit_evaluations!(restored,store,agenda,refs;change_process=process)
            @test restored.evaluations[ref]==feedback
            isnothing(process) || @test_throws ErrorException T.restore_circuit_evaluations!(restored,store,agenda,refs)
            if name=="rate-0.25"
                altered=deepcopy(feedback)
                altered["surprise"]["variational_fit"]["posterior_gap"]=2.0
                invalid=(;evaluation_refs=Dict(ref=>T.save_circuit_blob(store,altered)))
                @test_throws ErrorException T.restore_circuit_evaluations!(restored,store,agenda,invalid;change_process=process)
            end
            config=isnothing(process) ? Dict() : Dict("learning"=>Dict("circuit_policy"=>Dict("change_process"=>process)))
            push!(artifact,(;name,prediction=sealed,feedback,config,job,decision=(;effect_declarations=item.forecasts)))
            return feedback
        end
    end

    for c in (0.0,0.25,1.0)
        feedback=evaluate("rate-"*string(c),c)
        comparison=feedback["change_comparison"]
        event=(1-c)*0.52+c*0.4
        @test comparison["change_probability"]≈c*0.4/event
        @test last(comparison["layers"])["log_bayes_factor"]≈log(0.4/0.52)
        entries=feedback["surprise"]["entries"]
        @test entries["shannon.mixed"]["value"]≈-log(event)
        @test entries["state_prediction_error.mixed"]["value"]≈1-event
        mean=(1-c)*0.61+c*0.475
        @test only(entries["absolute_error.mixed"]["value"])["value"]≈1-mean
        @test only(entries["squared_error.mixed"]["value"])["value"]≈(1-mean)^2
        @test entries["bayesian.mixed"]["status"]=="qualified"
        @test entries["postdictive.mixed"]["scope"]=="same_input_frozen_parameters"
        a=log(((1-c)*0.8+c*0.5)*0.6)
        b=log(((1-c)*0.2+c*0.5)*0.2)
        expected=min(-a,-log(2)-(a+b)/2)
        proof=feedback["surprise"]["variational_fit"]
        @test entries["minimized_free_energy"]["value"]≈expected
        @test entries["minimized_free_energy"]["scope"]=="propagated_structure_prior"
        @test proof["neg_log_evidence"]≈-log(event)
        @test proof["posterior_gap"]≈expected+log(event)
        @test proof["winner"]==(c==1.0 ? ["1","2"] : ["1"])
    end
    undeclared=evaluate("no-prior",nothing)
    @test undeclared["change_comparison"]["change_probability_status"]=="no_qualified_change_rate"
    @test undeclared["surprise"]["entries"]["shannon.mixed"]["status"]=="unsupported"
    @test undeclared["surprise"]["entries"]["minimized_free_energy"]["scope"]=="frozen_structure_prior"
    @test undeclared["surprise"]["entries"]["minimized_free_energy"]["value"]≈-log(0.48)
    unavailable=evaluate("no-weight-evidence",0.25;prior_receipt=false)
    @test last(artifact).prediction["change_rate"]["status"]=="no_prospective_weight_evidence"
    @test unavailable["change_comparison"]===nothing
    @test unavailable["surprise"]["entries"]["shannon.mixed"]["status"]=="unsupported"
    @test unavailable["surprise"]["entries"]["minimized_free_energy"]["reason"]=="unresolved_structure_prior"
    @test !haskey(unavailable["surprise"],"variational_fit")
    partial=evaluate("partial-read",0.25;measured=nothing)
    @test partial["surprise"]["entries"]["shannon.mixed"]["value"]≈-log(0.8)
    @test partial["surprise"]["entries"]["absolute_error.mixed"]["status"]=="incomplete"
    @test partial["surprise"]["variational_fit"]["read_positions"]==[1]
    exact=evaluate("exact-posterior-in-family",1.0;forecasts=(regular[2],regular[2]))
    exact_fit=exact["surprise"]["variational_fit"]
    @test exact_fit["exact_posterior_in_family"] && iszero(exact_fit["posterior_gap"])
    @test exact_fit["winner"]==["1","2"]
    @test exact["surprise"]["entries"]["minimized_free_energy"]["value"]≈-log(0.2)
    uniform=fill(1/12,12)
    large=evaluate("larger-variational-family",nothing;forecasts=fill(regular[2],12),weights=uniform,reset_prior=uniform)
    large_fit=large["surprise"]["variational_fit"]
    @test length(large_fit["winner"])==length(large_fit["size_objectives"])==12
    @test large_fit["exact_posterior_in_family"] && iszero(large_fit["posterior_gap"])
    @test large["surprise"]["entries"]["minimized_free_energy"]["value"]≈-log(0.2)
    rare=([0.0,-1000.0,nothing,nothing],[-log(2),-1001.0,-log(2),nothing])
    tail=evaluate("underflow-event",0.25;forecasts=rare)
    @test tail["surprise"]["entries"]["shannon.mixed"]["value"]>1000
    @test tail["surprise"]["entries"]["shannon.mixed"]["reason"]=="numeric_underflow"
    @test tail["surprise"]["entries"]["minimized_free_energy"]["value"]>1000
    impossible=evaluate("structural-zero",0.25;forecasts=([0.0,nothing,nothing,nothing],[-log(2),nothing,-log(2),nothing]))
    @test impossible["change_comparison"]["change_probability_status"]=="zero_observation_support"
    @test impossible["surprise"]["entries"]["shannon.mixed"]["value"]=="positive_infinity"
    @test impossible["surprise"]["entries"]["minimized_free_energy"]["reason"]=="zero_observation_support"
    @test !haskey(impossible["surprise"],"variational_fit")
    one=evaluate("one-joint-support",0.25;forecasts=(regular[1],[0.0,nothing,nothing,nothing]))
    @test one["surprise"]["variational_fit"]["winner"]==["1"]
    @test length(one["surprise"]["variational_fit"]["size_objectives"])==1
    @test one["surprise"]["variational_fit"]["exact_posterior_in_family"]
    @test one["surprise"]["entries"]["minimized_free_energy"]["value"]≈-log(0.725*0.6)
    unlikely=evaluate("underflow-posterior",1e-200;forecasts=([nothing,0.0,nothing,nothing],rare[2]),
        reset_prior=[1e-200,1.0])
    change=unlikely["change_comparison"]
    @test change["change_probability_status"]=="numeric_underflow" && change["change_probability"]==0.0
    @test change["change_log_probability"] < -900
    eligible=only(row for row in artifact if row.name=="rate-0.25")
    ticket=deepcopy(eligible.prediction)
    excluded=Dict("id"=>"excluded","weight_status"=>"excluded","weight"=>0.0,"log_weight"=>nothing,
        "posterior_ref"=>"excluded-posterior","forecast"=>Dict("status"=>"excluded_by_evidence"))
    push!(ticket["members"],excluded)
    ticket["change_rate"]=frozen_wire(T.frozen_circuit_change_rate(ticket,eligible.config["learning"]["circuit_policy"]["change_process"]))
    feedback=eligible.feedback
    outcomes=NamedTuple[(;id=o["id"],status=o["status"],log_probability=o["log_probability"],direct=get(o,"direct",nothing))
        for o in feedback["members"]]
    push!(outcomes,(id="excluded",status="unknown",log_probability=nothing,direct=nothing))
    propagated=T.propagated_surprise(ticket,(;members=outcomes,mass_status=feedback["mass_status"]))
    @test propagated.logp≈-feedback["surprise"]["entries"]["shannon.mixed"]["value"]
    first_read=first(outcomes)
    outcomes[1]=merge(first_read,(status="unknown",log_probability=nothing))
    unresolved=T.propagated_surprise(ticket,(;members=outcomes,mass_status="unresolved"))
    @test unresolved.mass_status=="unresolved" && unresolved.logp===nothing && unresolved.posterior===nothing
    ticket["variational_contract"]=frozen_wire(T.frozen_variational_contract(ticket))
    unresolved_fit=T.variational_free_energy(ticket,(;members=outcomes,actual=[0,"i1;"]))
    @test unresolved_fit.entry.reason=="unresolved_observation_likelihood" && isnothing(unresolved_fit.proof)
    unread_fit=T.variational_free_energy(ticket,(;members=outcomes,actual=[nothing,nothing]))
    @test unread_fit.entry.reason=="unread_observation" && isnothing(unread_fit.proof)
    delete!(ticket,"change_rate")
    ticket["members"][1]["log_weight"]=0.0
    ticket["members"][2]["weight_status"]="numeric_unknown"
    ticket["members"][2]["weight"]=nothing
    ticket["members"][2]["log_weight"]=-1000.0
    @test [m.log_weight for m in T.variational_structure_prior(ticket)]==[0.0,-1000.0]

    path=get(ENV,"TD_TEST_CONFIGURED_CHANGE",nothing)
    isnothing(path) || T.atomic_json(path,(;cases=artifact))
end
