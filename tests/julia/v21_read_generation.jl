using Test,TddESCat

@testset "同一读数事务按价格、输入共享、实际冲突和余量分解" begin
    T=TddESCat
    base=T.build_generator()
    function ports(label="r",price=1;shared=true)
        [(;cost=2,inputs=[(shared ? label : label*string(i),price)]) for i in 1:3]
    end
    rows=[(;public_key=i,summary=0,values=v,answer=v[1]) for (i,v) in
        pairs([(0,0,0),(1,1,1),(1,0,0)])]
    for trace in (true,false)
        pass=T.ReadGenerationPass(base;trace)
        a=T.separate_readings(rows,ports();generator=pass)
        @test a.status==:solved && a.selected==[1]
        original=copy(pass.counters)
        a.selected[1]=3
        b=T.separate_readings(rows,ports("other");generator=pass)
        @test b.selected==[1] && b.work==a.work && b.witnesses==a.witnesses
        @test pass.questions==2
        @test all(pass.counters[k]==2v for (k,v) in original)
        paid=T.read_factorization(pass)
        @test paid.executed==original && paid.rounds==2length(paid.reused)
        @test paid.reused==[(i+paid.rounds÷2,i) for i in 1:(paid.rounds÷2)]
        @test length(pass.records)==(trace ? paid.rounds : 0)
        if trace
            @test all(r->r.result==T.execute_generator(base,r.q;limit=r.limit),pass.records)
            @test length(T.retained_generation_cases(pass,(;root="a"),1))==1
        end
        for changed in (ports("r",2),ports("r",1;shared=false))
            current=T.separate_readings(rows,changed;generator=pass)
            @test current==T.separate_readings(rows,changed)
            @test T.read_factorization(pass).reused==paid.reused
        end
        altered=copy(rows)
        altered[2]=merge(altered[2],(;values=(1,1,0)))
        @test T.separate_readings(altered,ports();generator=pass)==T.separate_readings(altered,ports())
        @test length(T.read_factorization(pass).reused)==length(paid.reused)+1
        left=T.DiscoveryWork(1)
        @test T.separate_readings(rows,ports();generator=pass,work=left).status==:work_limit
        @test left.remaining==0 && left.used==1
        @test length(T.read_factorization(pass).reused)==length(paid.reused)+1
        # Each new group has its own evidence and computation budget.
        other=T.ReadGenerationPass(base;trace)
        @test T.separate_readings(rows,ports();generator=other)==b
        @test isempty(T.read_factorization(other).reused)
    end
end

@testset "冲突原像、共享依赖和预算共同决定计算，变换后逐项复验" begin
    T=TddESCat
    base=T.build_generator()
    ports=[(;cost=4,inputs=[("a",7),("a",7),("b",0)]),
           (;cost=3,inputs=[("a",7)]),(;cost=6,inputs=[("b",0)])]
    costs=getproperty.(ports,:cost)
    pass=T.ReadGenerationPass(base;trace=true)
    plan=T.prepare_generation_pass(pass,ports,costs)
    cuts=[BitSet([1,2]),BitSet([1,3])]
    original=T.generated_read_cover!(plan,cuts,T.DiscoveryWork(100))
    @test original==T.minimum_read_cover(cuts,costs,T.DiscoveryWork(100);reads=ports)
    first=T.captured_generation_example(pass,"proof",1)
    first.trace.selected[1]=0
    push!(first.q.rows[1],4)
    empty!(first.q.resources[1])
    @test T.generated_read_cover!(plan,cuts,T.DiscoveryWork(100))==original
    # A change to an earlier cut invalidates even an identical final cut.
    delete!(cuts[1],1)
    @test T.generated_read_cover!(plan,cuts,T.DiscoveryWork(100))==
        T.minimum_read_cover(cuts,costs,T.DiscoveryWork(100);reads=ports)!=original
    push!(cuts[1],1)
    @test T.generated_read_cover!(plan,cuts,T.DiscoveryWork(99))==original
    reverse!(cuts)
    @test T.generated_read_cover!(plan,cuts,T.DiscoveryWork(100))==original
    reverse!(cuts)
    @test T.read_factorization(pass).reused==[(2,1)]
    tiny=T.DiscoveryWork(1)
    @test isnothing(T.generated_read_cover!(plan,cuts,tiny)) && tiny.remaining==0
    @test isnothing(T.generated_read_cover!(plan,cuts,T.DiscoveryWork(1)))
    @test T.read_factorization(pass).reused==[(2,1),(7,6)]
    ports[2].inputs[1]=("b",0)
    costs[2]+=2
    # Mutating the original port array cannot change the frozen plan.
    @test T.generated_read_cover!(plan,cuts,T.DiscoveryWork(100))==original
    repriced=T.prepare_generation_pass(pass,ports,costs)
    @test_throws ErrorException T.generated_read_cover!(plan,cuts,T.DiscoveryWork(100))
    @test T.generated_read_cover!(repriced,cuts,T.DiscoveryWork(100))==
        T.minimum_read_cover(cuts,costs,T.DiscoveryWork(100);reads=ports)
    @test T.read_factorization(pass).reused==[(2,1),(7,6),(8,1)]
    @test all(r->r.result==T.execute_generator(base,r.q;limit=r.limit),pass.records)
    # Word boundaries, duplicate resources, zero and maximum legal prices.
    for n in (1,63,64,65,129), p in (0,typemax(Int)-n)
        ports=[(;cost=1,inputs=[("g",p),("g",p)]) for i in 1:n]
        q=T.prepare_generation_pass(pass,ports,ones(Int,n))
        m=[BitSet([1,n]),BitSet([n])]
        @test T.generated_read_cover!(q,m,T.DiscoveryWork(100))==
            T.minimum_read_cover(m,ones(Int,n),T.DiscoveryWork(100);reads=ports)==[n]
    end
    @test_throws ArgumentError T.prepare_generation_pass(pass,[(;cost=1,inputs=[("g",typemax(Int))])],[1])
end

function read_generation_fixture(;opportunity_version=0)
    T=TddESCat
    groups=Dict{String,Union{Nothing,String}}()
    registry=T.read_generation_journal(;opportunity_version)
    records=NamedTuple[]
    function material(i)
        rows=[(;event_id="e$i",before_id="b$i"),(;event_id="f$i",before_id="c$i")]
        get!(groups,"e$i","g$i")
        get!(groups,"f$i","h$i")
        return rows
    end
    function work(i;repeat=false,unconfirmed=false,invalid=Set{String}(),trivial=false,shared=nothing,
                  cheaper=false,disjoint=false)
        rows=material(i)
        unconfirmed && (groups["e$i"]=nothing)
        isnothing(shared) || (groups["e$i"]=shared)
        r=T.begin_read_generation(registry,rows,groups,invalid)
        ports=[(;cost,inputs=Tuple{String,Int}[]) for cost in (cheaper ? (4,1,2,3) : (1,1,1,1))]
        values=disjoint ? [(0,0,0,0),(1,1,0,0),(0,0,1,1)] :
            [(0,0,0,0),(1,1,1,0),cheaper ? (1,1,0,1) : (1,0,0,1)]
        cases=[(;summary=0,public_key=v,values=v,answer=trivial ? 0 : maximum(v)) for v in values]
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
        length(ARGS)<=2 && !isfile(first(ARGS)) || error("Invalid output")
        T.atomic_json(first(ARGS),f.records)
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

@testset "只用父项的实际剩余分支判断机会并保留独立源" begin
    T=TddESCat
    # Two distinct targets for seven selectors, neither with a legal
    # exchange or conclusion. Every failed proof must be accounted for.
    q=T.generation_question([[1,2,3],[1,4,5],[2,4,6],[3,5,6]],ones(Int,6))
    fork=(;selected=Int[],pivot=[1,2,3],remaining=[1,2,3])
    case=(;id="no",q,trace=(;forks=[fork]))
    blocked=T.read_opportunity([case])
    @test blocked==(;forks=1,selectors=7,aliases=5,exchanges=4,conclusions=2,witness=nothing)
    empty=(;case...,trace=(;forks=[merge(fork,(;remaining=Int[]))]))
    @test T.read_opportunity([empty]).selectors==0
    # Earliest and latest are insufficient. The interior target only
    # becomes available through the resource/price-sensitive selectors.
    q=T.generation_question([[1,2,3],[1,2,4],[2,3,4]],Int[5,1,5,1])
    hidden=(;id="yes",q,trace=(;forks=[fork]))
    mixed=T.read_opportunity([case,empty,hidden,case])
    @test mixed.forks==3 && mixed.witness.id=="yes"
    @test mixed.witness.kind=="conclusion" && mixed.witness.proof.port==2
    @test mixed.witness.selectors==[3,4,6]

    f=read_generation_fixture(;opportunity_version=1)
    for i in 1:8
        actual=f.work(i)
        @test haskey(actual,:opportunity) && !isnothing(actual.opportunity.witness)
        @test actual.epoch==(i-1)÷4
    end
    @test length(f.journal().grants)==2
    # No untested definition influences which parent branches were useful.
    @test f.work(9;cheaper=true).decision.status=="first_training"
    skip=f.work(10;repeat=true,disjoint=true)
    @test skip.decision.status=="no_opportunity" && isnothing(skip.opportunity.witness)
    @test skip.questions==2 && length(skip.sources)==1 && !isempty(skip.execution.reused)
    @test skip.counters["states"]==2*skip.execution.executed["states"]>0
    @test skip.opportunity.conclusions>0 && length(f.journal().pending)==1
    approved=f.work(11;shared="g10",cheaper=true)
    @test approved.decision.status=="proposed" && isempty(approved.shared)
    @test approved.epoch==2 && length(f.journal().grants)==2
    @test f.work(12;cheaper=true).decision.status=="first_validation"
    rejected=f.work(13;disjoint=true)
    @test rejected.decision.status=="no_opportunity" && length(f.journal().pending)==3
    promoted=f.work(14;shared="g13",cheaper=true)
    @test promoted.epoch==2 && promoted.decision.status=="verified"
    @test length(f.journal().grants)==3
    parent=f.journal().grants[2]
    child=f.journal().grants[3]
    @test child.prior==parent.definition && child.parent==parent.program.definition && child.through==14
    @test isdisjoint([skip.scope.root,rejected.scope.root],child.roots)
    @test Set(child.training)==Set([only(f.records[9].packet.sources),only(f.records[11].packet.sources)])
    @test Set(child.sources)==Set([only(f.records[12].packet.sources),only(f.records[14].packet.sources)])
    used=f.work(15;cheaper=true)
    @test used.proof==child.definition && used.epoch==3 && used.counters["states"]<promoted.counters["states"]
    @test f.work(16;invalid=Set(["b12"])).epoch==2
    @test f.work(17;invalid=Set(["e5"])).epoch==1
    @test f.work(18;invalid=Set(["e1"])).epoch==0
    @test f.work(19;invalid=Set(["b10"]),cheaper=true).epoch==3
    @test f.work(20;shared="h14").epoch==2
    @test f.work(21;invalid=Set([parent.definition])).epoch==1
    @test f.work(22;invalid=Set([child.proposal])).epoch==2
    @test f.work(23;cheaper=true).epoch==3
    journal=f.journal()
    idx=only(findall(s->s.order==10,journal.sources))
    tampered=deepcopy(journal)
    sample=tampered.sources[idx]
    tampered.sources[idx]=merge(sample,(;opportunity=merge(sample.opportunity,(;conclusions=0))))
    @test_throws ErrorException T.restore_read_generation(tampered,f.groups)
    @test_throws ErrorException T.restore_read_generation(merge(journal,(;opportunity_version=0)),f.groups)
    removed=deepcopy(journal)
    deleteat!(removed.sources,only(findall(s->s.order==22,removed.sources)))
    @test_throws ErrorException T.restore_read_generation(removed,f.groups)
    @test_throws ErrorException T.read_generation_journal(;opportunity_version=true)
    if abspath(PROGRAM_FILE)==abspath(@__FILE__) && length(ARGS)==2
        !ispath(ARGS[2]) || error("Output exists")
        T.atomic_json(ARGS[2],f.records)
    end
end
