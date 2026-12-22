using Test,TddESCat

@testset "从原生公开前缀重读全部实发点击的混合结果、逐删反例" begin
    T=TddESCat
    for run in T.read_json(only(ARGS))
        trace=T.recover_run(T.RunStore(run["public"]);read_only=true)
        history=NamedTuple[]
        previous=nothing
        n=0
        for entry in trace
            e=entry.event
            action=e["action"]
            if action["id"]==0
                empty!(history)
            else
                before=last(previous.observation.frames)
                after=last(entry.observation.frames)
                if action["id"]==6
                    n+=1
                    expected=run["queries"][n]
                    @test e["event_id"]==expected["event"] && T.scoped_event_root(e)==expected["root"]
                    op=T.freeze_response_operator(history,e["before_ref"],before,action)
                    @test T.parse_json(T.JSON.json((;domain=get(op,:domain,nothing))))["domain"]==expected["domain"]
                end
                pattern=T.receipt_pattern(previous,entry)
                if action["id"]!=7 && pattern.boundary==:continuous && entry.observation.state=="NOT_FINISHED" &&
                    all(w->w.alignment==:aligned,pattern.windows)
                    sample=(;before_id=e["before_ref"],event_id=e["event_id"],action=action["id"],before,after)
                    push!(history,(;sample,effects=(;pattern),action))
                else
                    empty!(history)
                end
            end
            previous=entry
        end
        @test n==length(run["queries"])
    end
end
