using Test,TddESCat

@testset "在同一原生公开前缀上逐相位独立还原拆并来源" begin
    T=TddESCat
    for run in T.read_json(only(ARGS))
        original=T.recover_run(T.RunStore(run["public"]);read_only=true)
        previous=nothing
        n=0
        for entry in original
            if entry.event["action"]["id"]!=0
                n+=1
                expected=run["actions"][n]
                @test entry.event["event_id"]==expected["event"] && T.scoped_event_root(entry.event)==expected["root"]
                regions=T.receipt_regions(entry;previous)
                roles=T.partition_role_candidates(previous.observation,entry.observation,regions,previous.event["event_id"];
                    prior=previous,entry,isolated=expected["isolated"])
                @test T.parse_json(T.JSON.json(T.partition_role_receipt(roles)))==expected["partitions"]
            end
            previous=entry
        end
        @test n==length(run["actions"])
    end
end
