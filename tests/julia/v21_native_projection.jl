module NativeProjectionTests
using Test,TddESCat,Random
const T=TddESCat
const N=T.NativeActionCategory
const A=T.AdjacentEffects
const G=T.CommonControl

@testset "配置缺失、运行时漂移和禁止静默降级" begin
    @test_throws ErrorException N.projection([1],[1],[1])
    @test_throws ErrorException N.with_backend(()->nothing,nothing)
    identity=N.contract()
    @test identity["version"]==3
    mktempdir() do dir
        file=joinpath(dir,"pins.toml")
        @test_throws ErrorException N.contract(;path=file)
        @test isnothing(N.contract(true;path=file))
        raw=read(N.backend_file(),String)
        parsed=T.TOML.parse(raw)
        write(file,replace(raw,parsed["executable"]=>joinpath(dir,"missing")))
        @test_throws ErrorException N.contract(;path=file)
        write(file,replace(raw,first(parsed["package_roots"])=>joinpath(dir,"missing")))
        @test_throws ErrorException N.contract(;path=file)
        write(file,replace(raw,parsed["versions"]["cap"]=>"0.0.0"))
        drift=N.contract(;path=file)
        @test drift["settings"]!=identity["settings"]
        issued=Ref(false)
        @test_throws ErrorException N.with_backend(()->(issued[]=true),identity;path=file)
        @test_throws ErrorException N.with_backend(()->(issued[]=true),drift;path=file)
        @test !issued[]
    end
end

@testset "子串只保存可见值，秩分解不能签发构造问题" begin
    s=SubString("secret-公开-tail",8,11)
    sample=Dict{String,Any}("members"=>AbstractString[s,"keep",SubString("gone",1,0)],
                             "origin"=>s,"typed"=>[s])
    bytes=T.JSON.json(T.pack_cognition(sample))
    @test !occursin("secret",bytes) && !occursin("-tail",bytes)
    recovered=T.unpack_cognition(T.parse_json(bytes))
    @test sample==recovered
    @test eltype(recovered["members"])===AbstractString
    @test recovered["origin"] isa SubString{String}
    @test eltype(recovered["typed"])===SubString{String}
    rank=(;certificate=(;relation="r",readable=true,rank=1,row_pivots=[1],column_pivots=[1],left=[1],right=[1]))
    typed=(;certificate=(;question="q",evidence_ref="r"),structure=(;definition="d"))
    effect=(;family=:translation,output_relation=rank)
    @test isnothing(T.output_task_certificate(rank))
    @test isnothing(T.output_observation_port(nothing,effect,(;output_inputs=()),nothing,nothing,nothing,nothing,nothing))
    @test T.output_task_certificate(typed)==typed.certificate
end

@testset "相同已见命令只暂缓普通探索，保留持续控制和反证" begin
    k=(6,9,7)
    settings=(;revisits=(;resolved=[k]))
    function offer(action,question)
        (;action,question,source=:endpoint,reason="test_endpoint_transform",control=false)
    end
    p=offer(T.click_action((9,7)),"q")
    q=offer(Dict("id"=>1),"fresh")
    ready=Set(["q","fresh"])
    priority=Set(["q"])
    project(group;opts=settings)=T.project_exploration(group,priority,ready,opts)
    both=[p,q]
    @test project(both)==([q],ready)
    @test project([p])==([p],priority)
    h=(;ticket="proposed",window=2,continuation=false,changed_action=false,answer=:unknown)
    start(h)=merge(p,(;source=:relation,reason="test_history_response",subject=(1,2,3,4,(;history=h))))
    initial=[start(h),q]
    @test project(initial)==(initial,priority)
    independent=(;revisits=(;resolved=[k],reproduced=[k]))
    @test project(initial;opts=independent)==([q],ready)
    @test project([start(h)];opts=independent)==([start(h)],priority)
    for guard in ((;continuation=true),(;changed_action=true),(;controlled_requirement="control"),
                  (;ticket=nothing),(;window=1),(;answer=:known))
        protected=[start(merge(h,guard)),q]
        @test project(protected;opts=independent)==(protected,priority)
    end
    @test project(both;opts=merge(settings,(;history=["open"])))==(both,priority)
    for protected in ((;control=true),(;source=:repeat_confirmation),(;common_probe=1),
                      (;endpoint_repetition=true),(;visual_continuation=true))
        group=[merge(p,protected),q]
        @test project(group)==(group,priority)
    end
end

@testset "原生共同子对象、后继细化和前置共享" begin
    rng=MersenneTwister(51)
    future=[[2,-2],[3,-2],[0,-1],[5,-2],[6,-2],[0,-1],[7,-1],[7,0]]
    reference=G.continuation_classes(G.continuations(future))
    N.with_backend(N.contract()) do
        worker=N.CHANNEL[]
        @test N.with_backend(()->N.CHANNEL[],N.contract())===worker
        @test_throws ErrorException N.with_backend(()->nothing,nothing;frozen=true)
        for n in (1,2,7,8,9,32,89,513)
            legs=ntuple(j->rand(rng,1:min(j+1,n),n),3)
            q=N.projection(legs...)
            tuples=collect(zip(legs...))
            @test q.representative==[findfirst(==(r),tuples) for r in tuples]
            @test q.classes==length(unique(tuples))
            @test q.failed==[length(unique(tuples[legs[1].==k]))>1 for k in legs[1]]
        end
        q=N.projection([1,1,1,2],[1,1,1,1],[1,2,1,2])
        @test q.blocks==2 && q.classes==3 && q.conflicts==1 && q.common==2
        calls=worker.counts[8]
        @test N.projection([1,1,1,2],[1,1,1,1],[1,2,1,2])===q && worker.counts[8]==calls
        N.begin_dispatch!()
        @test N.projection([1,1,1,2],[1,1,1,1],[1,2,1,2])==q && worker.counts[8]==calls+1
        @test_throws ErrorException N.check_projection([1,1],[1,1],[1,2],[1,1,1,0,1,1,0,0])
        part=G.continuation_classes(G.continuations(future))
        @test part.quotient==reference.quotient && part.rounds==reference.rounds
        @test !isempty(part.native_partition) && first(part.native_partition).conflicts==1
        @test part.labels[1]==part.labels[4]!=part.labels[2]
        cases=[(;event="a",command=(1,-1,-1),windows=[[1]]),
               (;event="b",command=(1,-1,-1),windows=[[1]])]
        revisits(seg,succ)=T.checked_revisits("now",cases,seg,3,succ)
        @test isempty(revisits([1,1],[7,7]).resolved)
        @test revisits([1,2],[7,7]).resolved==[(1,-1,-1)]
        @test isempty(revisits([1,3],[7,8]).resolved)
        verified(seg,succ)=T.checked_revisits("now",cases,seg,3,succ;version=2)
        @test verified([1,2],[7,7]).reproduced==[(1,-1,-1)]
        @test isempty(verified([3,3],[7,7]).reproduced)
        @test isempty(verified([1,2],[7,8]).reproduced)
        cases[2]=merge(cases[2],(;windows=[[2],[1]]))
        @test isempty(revisits([1,3],[7,7]).resolved)

        trials=[(;key="k",reads=["before","x"],contrast=true,transfer=nothing),
                (;key="z",reads=["other"],contrast=false,transfer=nothing),
                (;key="k",reads=["x","y"],contrast=false,transfer=nothing)]
        request(id,version,reading=false)=(;obligation=(;models=[(;version)],endpoint_variable=id),
            definitions=["k"],reading,separation=1,declared=id)
        reqs=[request(1,"v"),request(2,"v"),request(3,"other"),request(4,"v",true)]
        offers=NamedTuple[]
        trace=NamedTuple[]
        T.build_endpoint_offers!(offers,reqs,nothing,trials,[(;id="v",reads=["measurement"])],
            nothing,nothing,Dict("id"=>2),nothing,nothing,trace)
        @test length(offers)==4 && only(trace).classes==3
        @test only(trace).original==10 && only(trace).indexed==4 && only(trace).visited==5
        @test offers[1].reads===offers[2].reads && offers[1].reads==["before","x","y"]
        @test offers[1].reads!==offers[3].reads && offers[4].reads==["measurement"]
        @test offers[1].obligation!=offers[2].obligation
        @test T.transition_carrier(trials)==(;ids=["k","z"],contrast=true)
    end
end

@testset "重复端点列表的存储和展开保持字节语义" begin
    mktempdir() do dir
        store=T.RunStore(dir)
        ids=[string(i;base=16,pad=64) for i in 1:30]
        rows=[(;reason="test_endpoint_transform",source=:endpoint,question=string(i),
            subject=(:test_endpoint_transform,(6,3,1),ids,String[],nothing)) for i in 1:7]
        record=Dict{String,Any}("task_arbitration"=>(;choice=first(rows),baseline=nothing,candidates=rows),
            "question_contracts"=>[rows[2]],"command_id"=>"c000000017")
        name="c000000017.json"
        T.write_public_decision(store,name,record)
        stored=read(T.store_path(store,"decisions",name),String)
        @test occursin("effect_question_storage",stored)
        @test T.read_public_decision(store,name)==T.parse_json(T.JSON.json(record))
    end
end
end
