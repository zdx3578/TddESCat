module V22RuntimeTransferChecks
using TddESCat,Test
const T=TddESCat
const N=T.NativeActionCategory
const A=T.AdjacentEffects
const V=T.V22Transfer

function frame(x;u=9,v=2)
    grid=fill(UInt8(v),12,12)
    grid[[4,8],x+1].=u
    grid
end

function entry(name,prev,x,id;level=1)
    observation=T.PublicObservation("target-new","run",[frame(x)],"NOT_FINISHED",level,4,
                                    Dict("id"=>id),[1,2,3,4,7],false)
    (;observation,event=Dict("event_id"=>name,"before_ref"=>prev))
end

trial(a,b)=T.PublicTrial(T.motion_example(a,b),b.observation.action,T.observed_effects(a,b))
option(id)=(;rank=(1,0),action=Dict("id"=>id),follow=nothing,experiment=nothing,chosen=nothing,unvisited=false)

function issue(k,e,options;locked=false,id=nothing)
    m=A.Memory(;solve=N.solve)
    prefix=T.prepare_response_prefix!(m,k,e,Dict();locked,require_sources=false)
    proposal=T.adjacent_selection(m,k,e,option.(options);locked,prefix)
    choice=isnothing(id) ? proposal.item.action : Dict("id"=>id)
    ticket=T.adjacent_commitment(m,e,choice,proposal,isnothing(id) ? :base : :other;archive=k)
    @test all(e->e ∉ ticket.transport.extra,Base.tail.(ticket.forecast.confirmed))
    @test issubset(ticket.transport.reads,ticket.reads)
    ticket
end

function licensed(f,h,arm)
    mktempdir() do folder
        model=V.seal("target-new",["source-491"],Dict("source-491"=>h.atoms);arm).packet
        path=joinpath(folder,"prior.json")
        T.atomic_json(path,model)
        cfg=(;learning=Dict(),environment=Dict("game_selection"=>"explicit","competition_mode"=>false,"game_id"=>"target-new"),
            execution=Dict("v22_transfer_file"=>path,"v22_transfer_sha256"=>T.content_hash_file(path)))
        template=read(joinpath(@__DIR__,"../../config/v21_common_public25.toml"),String)
        config_path=joinpath(folder,"agent.toml")
        cp(joinpath(@__DIR__,"../../config/stitch.toml"),joinpath(folder,"stitch.toml"))
        setting="[execution]\nmax_ordinary_actions = 16\nv22_transfer_file = \"$path\"\n"*
            "v22_transfer_sha256 = \"$(T.content_hash_file(path))\""
        profile=replace(template,"[execution]"=>setting,"ls20-9607627b"=>"target-new")
        write(config_path,profile)
        loaded=T.load_run_config(config_path)
        @test loaded.path==config_path
        @test V.contract(loaded,false)==V.contract(cfg,false)
        write(config_path,replace(profile,"max_ordinary_actions = 16"=>""))
        @test_throws ArgumentError T.load_run_config(config_path)
        publication=V.contract(cfg,false)
        @test_throws ErrorException V.contract(cfg,true)
        @test_throws ErrorException V.with_prior(identity,cfg,Dict("transport_library"=>Dict()),false)
        V.with_prior(cfg,Dict("transport_library"=>publication),false) do
            V.verify_active!()
            f(model,V.ACTIVE[])
            open(path,"a") do file
                println(file)
            end
            @test_throws ErrorException V.verify_active!()
        end
        @test isnothing(V.ACTIVE[])
    end
end

include("v22_transfer_sequences.jl")

function exercise()
    h=V.History()
    for i in 1:2
        V.advance!(h,frame(3+i;u=5,v=0),frame(4+i;u=5,v=0),"s$(i-1)","s$i",(1,-1,-1))
    end
    check_sequences(h)
    k=T.OnlineKnowledge()
    a=entry("a",nothing,4,0)
    b=entry("b","a",5,4)
    c=entry("c","b",4,4)
    d=entry("d","c",5,4)
    push!(k.trials,trial(a,b))
    licensed(h,"sealed") do packet,state
        test=issue(k,b,[2,4])
        @test test.forecast.command==(4,-1,-1)
        @test test.transport.probe.issued && test.transport.probe.base
        @test test.transport.probe.proposal==(4,-1,-1)
        @test test.transport.reasons==[:bound]
        @test only(test.transport.items).providers==["game"]
        @test only(test.transport.items).changes==A.edits(frame(5),frame(6))
        @test isempty(test.transport.extra) # The full base predictor already supplies the same four writes.
        m=A.Memory(;solve=N.solve)
        cmd=(4,-1,-1)
        image=frame(5)
        common=A.common_forecast(m.history,image,cmd,b.observation.available_actions)
        g=A.generated_forecast(m.generated,m,image,cmd,common;equalize=N.equalize)
        base=T.finish_adjacent_suffix(m,b,cmd,g,nothing,nothing)
        @test isempty(base.forecast.edits)
        augmented=V.compose(m,b,cmd,g,nothing,base)
        @test augmented.transport.extra==A.edits(image,frame(6))
        @test isempty(augmented.forecast.confirmed)
        @test Base.tail.(augmented.forecast.edits)==augmented.transport.extra
        @test only(T.transport_settlement(test.transport,[frame(6)],true).confirmed)
        @test !only(T.transport_settlement(test.transport,[frame(4)],true).confirmed)
        @test T.transport_settlement(test.transport,[frame(4)],false).status==:boundary
        @test issue(k,b,[2,4])==test
        record=Dict("adjacent_effect"=>test,"action"=>Dict("id"=>4))
        @test isnothing(V.revision(k,b,record))
        witness=T.authority_right(V.revision(k,b,record;include_valid=true))
        @test witness[1:2]==(4,1) && witness[3]==witness[4]>0
        push!(k.dependencies.invalid,"b")
        @test V.revision(k,b,record).reason==:transfer_sources
        changed=T.authority_right(V.revision(k,b,record;include_valid=true))
        @test changed[1:3]==witness[1:3] && changed[4]!=witness[4]
        empty!(k.dependencies.invalid)
        @test isempty(issue(k,b,[2,4];locked=true).transport.trials)
        alternative=issue(k,b,[2,4];id=2)
        @test !alternative.transport.probe.issued && isempty(alternative.transport.extra)
        for issued in (test,alternative)
            quotient=issued.forecast.quotient
            @test !quotient.enabled && iszero(quotient.candidate_count)
            @test isempty(quotient.applied) && isempty(quotient.extra)
        end
        @test isempty(issue(k,b,[7]).transport.trials)
        if !isempty(ARGS)
            dest=only(ARGS)
            T.atomic_json(dest,(;packet,seal=state.prior.seal,test,alternative))
        end
        push!(k.trials,trial(b,c))
        push!(k.trials,trial(c,d))
        suspended=issue(k,d,[4])
        @test only(suspended.transport.trials).game.status==9
        @test !isempty(only(suspended.transport.trials).game.blockers)
        @test isempty(suspended.transport.items)
        resize!(k.trials,1)
        @test issue(k,b,[2,4])==test
        p=entry("p",nothing,3,0;level=0)
        q=entry("q","p",4,1;level=0)
        r=entry("r","q",5,1;level=0)
        k.trial_archive[("target-new",0,(12,12))]=[trial(p,q),trial(q,r)]
        both=issue(k,b,[4])
        @test only(both.transport.items).providers==["game","level"]
        @test both.transport.archived==["q","r"]
        @test isempty(both.transport.extra)
        empty!(k.trial_archive)
        @test only(issue(k,b,[4]).transport.items).providers==["game"]
        push!(k.dependencies.invalid,"b")
        @test isempty(issue(k,b,[4]).transport.items)
        empty!(k.dependencies.invalid)
    end
    licensed(h,"cold") do _,_
        test=issue(k,b,[2,4])
        @test test.forecast.command==(2,-1,-1)
        @test isnothing(test.transport.probe) && isempty(test.transport.items)
        trial=issue(k,b,[4])
        @test only(trial.transport.trials).game.status==2 && isempty(trial.transport.extra)
    end
end

@testset "同分试验、最终预测、移除依据与跨关负对照" begin
    N.with_backend(exercise,N.contract())
end
end
