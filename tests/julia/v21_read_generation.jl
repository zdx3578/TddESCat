using Test,TddESCat

function read_generation_fixture()
    T=TddESCat
    groups=Dict{String,Union{Nothing,String}}()
    registry=T.read_generation_journal()
    records=NamedTuple[]
    function material(i)
        rows=[(;event_id="e$i",before_id="b$i"),(;event_id="f$i",before_id="c$i")]
        get!(groups,"e$i","g$i")
        get!(groups,"f$i","h$i")
        return rows
    end
    function work(i;repeat=false,unconfirmed=false,invalid=Set{String}(),trivial=false,shared=nothing)
        rows=material(i)
        unconfirmed && (groups["e$i"]=nothing)
        isnothing(shared) || (groups["e$i"]=shared)
        r=T.begin_read_generation(registry,rows,groups,invalid)
        ports=[(;cost=1,inputs=Tuple{String,Int}[]) for _ in 1:4]
        cases=[(;summary=0,public_key=v,values=v,answer=trivial ? 0 : v[1]) for v in
            [(0,0,0,0),(1,1,1,0),(1,0,0,1)]]
        planned=T.separate_readings(cases,ports)
        routes=NamedTuple[]
        for _ in 1:(repeat ? 2 : 1)
            answer=T.separate_readings(cases,ports;generator=r.pass)
            @test answer.status==planned.status && answer.selected==planned.selected
            push!(routes,(;answer.selected,answer.work,conflict=[(;w.cut,w.selected) for w in answer.witnesses]))
        end
        packet=T.settle_read_generation!(registry,r,invalid)
        @test_throws ErrorException T.settle_read_generation!(registry,r,invalid)
        source=[(;before=k.before_id,event=k.event_id) for k in rows]
        push!(records,(;source,groups=copy(groups),invalid=sort!(collect(invalid)),routes,ports,packet))
        saved=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(registry))))
        registry=T.restore_read_generation(saved,groups)
        return packet
    end
    return (;material,work,groups,records,journal=()->registry)
end

@testset "读数生成编辑接入真实求解接口，按独立来源计票和恢复" begin
    T=TddESCat
    f=read_generation_fixture()
    open=f.work(1;repeat=true)
    @test open.decision.status=="first_training" && open.questions==2 && length(open.sources)==1
    @test length(f.journal().sources)==1
    @test f.work(2;shared="g1").decision.status=="shared"
    @test f.work(3;unconfirmed=true).decision.status=="unconfirmed"
    @test f.work(4;trivial=true).decision.status=="no_witness"
    @test f.work(5;invalid=Set(["b5"])).decision.status=="withdrawn"
    @test f.work(6).decision.status=="proposed"
    @test isempty(f.journal().grants)
    @test f.work(7).decision.status=="first_validation"
    issued=f.work(8)
    @test issued.epoch==0 && issued.decision.status=="verified"
    @test length(f.journal().grants)==1
    later=f.work(9)
    @test later.epoch==1 && later.proof==only(f.journal().grants).definition && later.counters["removed"]>0
    @test f.work(10).decision.status=="proposed"
    @test f.work(11).decision.status=="first_validation"
    released=f.work(12)
    @test released.epoch==1 && released.decision.status=="verified"
    @test length(f.journal().grants)==2
    newest=f.work(13)
    @test newest.epoch==2 && newest.counters["states"]<later.counters["states"]
    @test f.work(14;shared="g9").epoch==1
    @test f.work(15;shared="h1").epoch==0
    @test f.work(16;invalid=Set(["b9"])).epoch==1
    @test f.work(17;invalid=Set(["f1"])).epoch==0
    @test f.work(18;invalid=Set(["irrelevant"])).epoch==2
    @test f.work(19;invalid=Set([first(f.journal().grants).proposal])).epoch==0
    @test f.work(20).epoch==2
    @test f.work(21;unconfirmed=true).epoch==0
    @test_throws ErrorException f.work(1)
    journal=f.journal()
    for corrupt in (j->empty!(j.grants),j->reverse!(j.events),j->reverse!(j.sources),
            j->empty!(j.sources[1].cases),j->push!(first(j.sources).scope.support,"added"),
            j->push!(j.pending,1000),j->push!(first(j.sources).cases[1].q.rows[1],4))
        fake=deepcopy(journal)
        corrupt(fake)
        @test_throws ErrorException T.restore_read_generation(fake,f.groups)
    end
    @test_throws ErrorException T.restore_read_generation(journal,merge(f.groups,Dict("e1"=>"rogue")))
    @test T.bind_read_generation(Dict(),nothing)===nothing
    for frozen in (true,false)
        contract=Dict{String,Any}("frozen"=>frozen,"read_generation_version"=>1,"effect_invention_version"=>1)
        if frozen
            @test_throws ErrorException T.bind_read_generation(contract,nothing)
        else
            @test T.bind_read_generation(contract,nothing)==T.read_generation_journal()
            @test_throws ErrorException T.bind_read_generation(contract,(;state=(;)))
        end
    end
    if abspath(PROGRAM_FILE)==abspath(@__FILE__) && !isempty(ARGS)
        !isfile(only(ARGS)) || error("Output exists")
        T.atomic_json(only(ARGS),f.records)
    end
end

@testset "提出的编辑在验证前失效，不能换来源续签" begin
    T=TddESCat
    f=read_generation_fixture()
    f.work(1)
    edit=f.work(2)
    proposal=edit.decision.result.proposal
    @test f.work(3;invalid=Set([proposal.definition])).decision.status=="first_training"
    @test isempty(f.journal().proposal) && length(f.journal().pending)==1
    @test f.work(4).decision.status=="proposed"
    @test f.work(5).decision.status=="first_validation"
    @test f.work(6;invalid=Set(["b3"])).decision.status=="first_training"
    @test isempty(f.journal().grants)
    active=T.begin_read_generation(f.journal(),f.material(7),f.groups,())
    @test_throws ErrorException T.settle_read_generation!(f.journal(),active,Set(["b7"]))
end
