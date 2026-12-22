using Test, TddESCat

@testset "原始相位、既有问题、后续实发机会与两端来源" begin
    T=TddESCat
    for run in T.read_json(only(ARGS))
        store=T.RunStore(run["public"])
        trace=T.recover_run(store;read_only=true)
        bank=T.OnlineKnowledge()
        rebind=get(run,"rebind",false)
        n=0
        previous=nothing
        for entry in trace
            event=entry.event
            if event["action"]["id"]!=0
                n+=1
                row=run["rows"][n]
                @test row["event"]==event["event_id"]
                name=event["command_ref"]*".json"
                decision=T.read_json(T.store_path(store,"decisions",name))
                obs=previous.observation
                pending=haskey(decision,"isolated_probe") ? NamedTuple[] :
                    T.pending_observations(bank.dependencies,obs,event["before_ref"];rebind)
                @test T.parse_json(T.JSON.json((;pending)))["pending"]==row["pending"]
                selection=filter(p->p.action==event["action"],pending)
                check=T.read_json(T.store_path(store,"checks",name))
                feedback=something(check["public_relation_feedback"],Dict())
                questions=[(event=q["event"],action=q["action"],window=q["window"],id=q["id"],
                    points=Tuple.(q["points"])) for q in get(feedback,"residual_questions",())]
                check["public_relation_feedback"]=(residual_questions=questions,)
                if haskey(decision,"response_operator")
                    o=decision["response_operator"]
                    decision["response_operator"]=(status=o["status"],parts=[(writes=p["writes"],) for p in o["parts"]])
                end
                pattern=T.receipt_pattern(previous,entry)
                e=check["evidence"]
                effects=(;pattern,residual=Tuple.(e["residual"]),alternatives=String.(e["alternatives"]))
                if get(run,"role_questions",false)
                    decision["unclaimed_version"]=rebind ? 4 : 2
                    delta=Dict{String,Any}(e["public_delta"])
                    if haskey(delta,"competing_supports")
                        delta["competing_supports"]=[T.ColorCell[Tuple(cell) for cell in s] for s in delta["competing_supports"]]
                    end
                    effects=merge(effects,(event_id=event["event_id"],before_id=event["before_ref"],
                        action=event["action"],public_delta=delta))
                end
                contracts=NamedTuple[]
                if rebind
                    for p in selection
                        p.mode=="repeat" || continue
                        q=only(c for c in decision["question_contracts"] if
                            haskey(c,"observation_probe") && c["observation_probe"]["scope"]==p.scope)
                        @test T.parse_json(T.JSON.json((;probe=Base.structdiff(p,(role_rebinding=nothing,)))))["probe"]==
                            q["observation_probe"]
                        push!(contracts,(;question=q["question"],observation_probe=p))
                        # Project only onto the same observed reader, in memory.
                        q["observation_probe"]=T.parse_json(T.JSON.json(p))
                        candidate=only(x for x in decision["task_arbitration"]["candidates"] if x["question"]==q["question"])
                        candidate["observation_probe"]=q["observation_probe"]
                    end
                    filter!(p->p.mode!="repeat",selection)
                    T.check_role_permissions(bank.dependencies,contracts)
                end
                readings=T.read_observation_probes(contracts,selection,obs,entry.observation,event,pattern,effects.alternatives)
                recorded=T.close_observations!(bank,obs,entry.observation,event,effects,readings,decision,check)
                @test T.parse_json(T.JSON.json(recorded))==row["expected"]
                check["unclaimed"]=row["expected"]
                counts=Dict{String,Int}()
                T.check_observation_record!(bank.dependencies,obs,event,
                    rebind ? decision : Dict("unclaimed_version"=>get(decision,"unclaimed_version",1)),check,
                    Set{String}(),counts)
                @test sum(values(counts);init=0)==length(recorded.fresh)
            end
            previous=entry
        end
        @test n==length(run["rows"])
    end
end
