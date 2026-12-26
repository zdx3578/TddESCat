module AuthorityTrial
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory

function entry(rec)
    event=T.read_json(T.store_path(rec.store,"events",rec.before_ref*".json"))
    (;event,observation=rec.observation)
end

function proposal(rec,action;grants=(),bound=T.action_key(action))
    before=rec.before_ref
    slot=T.command_id(rec.next_sequence)
    candidates=[(;ready=true,action,question=q,control_use=(;scope,grant,mode=:adopt))
                for (q,(scope,grant)) in enumerate(grants)]
    task=(;choice=(;source=:base,action),candidates,served=Int[],ready=collect(eachindex(grants)))
    record=Dict{String,Any}("command_id"=>slot,"before_ref"=>before,"action"=>action,
        "task_arbitration"=>task,"adopted_proofs"=>[])
    early=[(;before=g["before"],scope=g["scope"],grant=g["grant"]) for g in T.prior_screening(rec)]
    isempty(early) || (record["withdrawn_before_dispatch"]=early)
    history=T.unsent_revisions(rec)
    isempty(history) || (record["unsent_revisions"]=history)
    seal=T.write_public_decision(rec.store,slot*".json",record)
    gate=(;before,command=bound,remaining=T.remaining_public_actions(rec),grants)
    (;before,decision_record=record,decision_sha256=seal,item=(;action),dispatch_scope=gate,
        arbitration=(;contracts=NamedTuple[],served=String[]))
end

function run(case)
    cfg=T.load_run_config(case["config"])
    game=case["game"]
    T.with_run(case["public"]) do store
        rec=T.Recorder(store,cfg)
        T.atomic_json(T.store_path(store,"learning","session.json"),
            (;native_action_category=N.contract(),frozen=false,raw_action_dispatch_version=1))
        @test T.open_scorecard!(rec)["completion"]=="confirmed"
        @test T.reset!(rec,game)["completion"]=="confirmed"
        @test isnothing(T.LIVE_AUTHORITY[])
        N.with_backend(N.contract()) do
            @test_throws ErrorException T.permit_prepared!(rec,Dict("kind"=>"action"))
        end
        @test isnothing(N.CHANNEL[])
        @test T.with_live_authority(()->isnothing(N.CHANNEL[]),rec,true)
        state=(knowledge=T.OnlineKnowledge(),)
        issue=(r,t)->T.dispatch_claimed_action!(r,entry(r),state,t,nothing,cfg)
        if case["mode"]=="drop"
            N.with_backend(N.contract()) do
                T.with_live_authority(rec,false) do
                    lost=issue(rec,proposal(rec,Dict("id"=>1)))
                    @test rec.frozen && isnothing(lost.resulting)
                    @test lost.command["completion"]=="outcome_unknown"
                    @test_throws ErrorException T.restore_authority!(rec)
                end
            end
            @test length(T.recover_run(store))==1
            @test_throws T.ProtocolError T.resume_recorder(store,cfg,T.recover_run(store))
            N.with_backend(N.contract()) do
                @test_throws ErrorException T.restore_authority!(rec)
            end
            return
        end
        click=Dict("id"=>6,"x"=>0,"y"=>63)
        withdrawn=(("test-scope","expired"),)
        early=(("earlier","discarded"),)
        pending=NamedTuple[]
        screen=grants->T.screen_control_grants!(pending,rec,state.knowledge.dependencies,grants,false)
        N.with_backend(N.contract()) do
            T.with_live_authority(rec,false) do
                @test screen(early)
                @test only(pending)==(;before=rec.before_ref,scope="earlier",grant="discarded")
                @test_throws ErrorException screen(early)
                @test isempty(T.unsent_revisions(rec))
                @test rec.ordinary_sent==0 && rec.next_sequence==3
            end
        end
        N.with_backend(N.contract()) do
            T.with_live_authority(rec,false) do
                @test_throws ErrorException T.with_live_authority(()->true,rec,false)
                @test_throws ErrorException screen(early)
                empty!(pending)
                @test !screen(()) && only(pending).scope=="earlier"
                corrupted=proposal(rec,click)
                delete!(corrupted.decision_record,"withdrawn_before_dispatch")
                @test_throws ErrorException issue(rec,corrupted)
                @test_throws ErrorException issue(rec,proposal(rec,click;bound=(6,1,63)))
                first=issue(rec,proposal(rec,click;grants=withdrawn))
                @test first.withdrawal.cause["reason"]=="grant"
                @test length(T.unsent_revisions(rec))==1
                @test rec.next_sequence==3 && rec.ordinary_sent==0
                @test length(T.records(store,"commands"))==2
                @test !ispath(T.store_path(store,"learning","authority","issued","c000000003.json"))
            end
        end
        # Fresh worker, same public prefix. Even a new decision cannot
        # reinsert the withdrawn right. No implicit retry is attempted.
        N.with_backend(N.contract()) do
            T.with_live_authority(rec,false) do
                @test_throws ErrorException issue(rec,proposal(rec,click;grants=withdrawn))
                @test rec.next_sequence==3
            end
        end
        N.with_backend(N.contract()) do
            T.with_live_authority(rec,false) do
                accepted=proposal(rec,click)
                result=issue(rec,accepted)
                @test result.resulting.event["action"]==click
                @test result.command["dispatch"]["decision_sha256"]==accepted.decision_sha256
                @test_throws ErrorException issue(rec,accepted)
                # Durable receipt, interrupted before the in-memory close.
                crash=(stage,_)->stage===:confirmed && throw(InterruptException())
                @test_throws InterruptException T.reset!(rec,game;hook=crash)
                @test !ispath(T.store_path(store,"learning","authority","closed","c000000004.json"))
                @test rec.ordinary_sent==1 && rec.sent_count==3
            end
        end
        sources=T.recover_run(store)
        @test length(sources)==3 && isnothing(N.CHANNEL[])
        restored=T.resume_recorder(store,cfg,sources).rec
        N.with_backend(N.contract()) do
            T.with_live_authority(restored,false) do
                result=issue(restored,proposal(restored,Dict("id"=>7)))
                @test result.resulting.event["sequence"]==5
                @test restored.sent_count==4 && restored.ordinary_sent==2
                @test isempty(T.unsent_revisions(restored))
            end
        end
        @test length(T.recover_run(store))==4
        # Re-open again to check the recovered settlement, including exact
        # counts rather than a matching slot number alone.
        N.with_backend(N.contract()) do
            @test T.with_live_authority(()->true,restored,false)
        end
        path=T.store_path(store,"learning","authority","closed","c000000003.json")
        saved=read(path)
        altered=T.read_json(path)
        altered["reply"][3]+=1
        T.atomic_json(path,altered)
        try
            N.with_backend(N.contract()) do
                @test_throws ErrorException T.restore_authority!(restored)
            end
        finally
            T.atomic_write(path,saved)
        end
        @test length(T.recover_run(store))==4
        N.with_backend(N.contract()) do
            T.with_live_authority(restored,false) do
                card=restored.card_id
                body=Dict("card_id"=>card)
                close()=T.prepare_command(restored,"close_scorecard",T.SCORECARD_CLOSE,body)
                @test_throws ErrorException T.prepare_command(restored,"close_scorecard",T.RESET_ROUTE,body)
                @test_throws ErrorException T.prepare_command(restored,"close_scorecard",T.SCORECARD_CLOSE,
                                                              Dict("card_id"=>"other"))
                @test_throws ErrorException T.prepare_command(restored,"open_scorecard",T.SCORECARD_OPEN,Dict())
                @test_throws ErrorException Base.ScopedValues.with(close,T.NATIVE_PERMISSION=>:already_issued)
                @test restored.next_sequence==6 && restored.card_id==card
                result=T.close_scorecard!(restored)
                @test result["completion"]=="confirmed" && isnothing(restored.card_id)
                @test_throws ErrorException T.close_scorecard!(restored)
                @test restored.next_sequence==7 && restored.sent_count==4 && restored.ordinary_sent==2
                for leaf in ("issued","closed")
                    @test !ispath(T.store_path(store,"learning","authority",leaf,"c000000006.json"))
                end
            end
        end
        @test length(T.recover_run(store))==4
        @test isnothing(N.CHANNEL[])
    end
end

@testset "锁内唯一许可、原始命令、撤证、断线和复原" begin
    for case in T.read_json(only(ARGS))
        run(case)
    end
end
end
