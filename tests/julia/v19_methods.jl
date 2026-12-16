using TddESCat, Test

@testset "从条件修订与计数解码生成新用途的构造程序" begin
    T=TddESCat
    index=T.DependencyIndex()
    function capture(f,event)
        traces=Dict{Symbol,NamedTuple}()
        Base.ScopedValues.with(T.DISCOVERY_TRACES=>traces) do
            f()
        end
        return T.publish_discovery_traces!(index,traces,event)
    end
    first_use=capture("first") do
        T.numeric_guard_distinctions(Dict("a"=>1,"b"=>2),
            [Dict("a"=>1,"b"=>0),Dict("a"=>0,"b"=>2)],["l","r"])
    end
    @test length(first_use)==1
    second_use=capture("second") do
        T.count_key_cover([(0,0,1),(1,0,2),(0,1,2)],(),(0,1),(2,))
    end
    @test length(second_use)==1
    groups=Dict(r=>"g-"*r for r in ("first","second","l","r","held"))
    @test isempty(T.available_discovery_sources(index,["unknown"];groups))
    @test isempty(T.available_discovery_sources(index,[]))
    sources=T.available_discovery_sources(index,["held"];groups)
    @test length(sources)==2
    method=T.discover_cover_method(sources)
    @test method.status==:generated && only(method.method.programs)==(;op=:different,outer=:all,inner=:any)
    @test T.discover_cover_method(T.available_discovery_sources(index,["second"];groups)).status==:insufficient_sources
    trace=Base.structdiff(only(second_use).material,(;event="second"))
    copied=T.DependencyIndex()
    published=T.publish_discovery_traces!(copied,Dict(:count_decoder=>trace),"fresh";before="pre")
    @test only(published).material.reads==["pre"]
    @test isempty(T.available_discovery_sources(copied,["pre"];groups=Dict("pre"=>"p","fresh"=>"f")))
    @test T.discover_cover_method([sources[1],merge(sources[2],(;event="first"))]).status==:insufficient_sources
    needs=[(;action=Dict("id"=>i),scope="unseen") for i in 1:3]
    strategies=[(;menu=[1,2],event="a"),(;menu=[2,3],event="b")]
    candidate=T.discover_preservation(method,needs,strategies)
    @test candidate.audit.status==:verified
    @test candidate.result==T.preservation_problem(needs,strategies)
    @test candidate.result.status=="new_requirement" && candidate.result.cover.selected==[1,3]
    @test last(candidate.audit.paths).accepted && !first(candidate.audit.paths).accepted
    @test candidate.audit.executions<length(candidate.audit.paths)
    arms=candidate.audit.comparison
    @test [(r.method,r.lower) for r in arms[1:4]]==[(false,false),(false,true),(true,false),(true,true)]
    @test all(r->r.status==:verified && r.chosen.recovery==:requirement,arms)
    @test last(arms).reverse_order && all(r->r.elapsed_ns>=0,arms)
    @test arms[3].work<arms[1].work
    warm=T.compare_discovery_transfer(method,needs[1:2],[(;menu=[1],event="new1"),(;menu=[2],event="new2")])
    @test !isempty(warm.results[4].transfer) && warm.results[4].executions<warm.results[3].executions
    @test isempty(warm.results[3].transfer)
    @test T.discover_cover_method(T.available_discovery_sources(index,["l"])).status==:insufficient_sources
    @test T.discover_cover_method(T.available_discovery_sources(index,["held"];groups=merge(groups,Dict("held"=>"g-l")))).status==:insufficient_sources
    @test all(p->p.program.recovery!=:strategy || !p.accepted,candidate.audit.paths)
    @test T.discover_preservation(method,needs,[(;menu=nothing,event=1)]).audit.status==:not_triggered
    basic=T.discover_preservation((;status=:insufficient_sources),needs,strategies)
    @test basic.result==T.preservation_problem(needs,strategies)
    @test basic.audit.primary==basic.audit.producer==:base_search && isempty(basic.audit.method.sources)
    @test basic.audit.problem==T.response_digest((;needs,strategies))
    @test !hasproperty(basic.audit,:comparison)
    for search in (method,nothing)
        interrupted=T.discover_preservation(search,needs,strategies;max_work=1)
        @test interrupted.audit.status==:work_limit && isnothing(interrupted.audit.producer)
        @test interrupted.result.status=="pending_method" && isnothing(interrupted.result.cover)
    end
    removed=T.discover_preservation(merge(method,(;definition="stale")),needs,strategies)
    @test removed.audit.status==:withdrawn && isnothing(removed.result.cover) && isnothing(removed.audit.producer)
    @test removed.audit.invalid_sources==["stale"] && removed.audit.actual==method.definition
    @test !hasproperty(removed.audit,:comparison) && !hasproperty(removed.audit,:paths)
    @test_throws ErrorException T.discover_preservation((;status=:no_verified_lowering),needs,strategies)
    for i in 0:7, j in 0:7
        rows=[(;menu=[k for k in 1:3 if !iszero(v & (1<<(k-1)))],event=e) for (e,v) in enumerate([i,j])]
        @test T.discover_preservation(method,needs,rows).result==T.preservation_problem(needs,rows)
    end
    @test T.generate_cover_program(_->true,method,needs,strategies,["a","b"];max_work=1).status==:work_limit
    @test T.generate_cover_program(_->false,method,needs,strategies,["a","b"]).status==:unresolved
    @test T.generate_cover_program(_->true,merge(method,(;definition="bad")),needs,strategies,["a","b"]).status==:withdrawn
    # A third schema, still with no precomputed incidence or answer in the input.
    rebound=T.generate_cover_program(method,[(;key=2),(;key=4)],[(;options=[4]),(;options=[2])],[2,4]) do c
        c.program.recovery==:requirement && c.cover.selected==[1,2]
    end
    @test rebound.status==:verified && rebound.solution.program.left==("key",)
    # The first successful proposal reads two differently named columns
    # and uses existential comparison on singleton menus.
    alias_needs=[(;alias=i,action=Dict("id"=>i)) for i in 1:2]
    alias_strategies=[(;available=[i],menu=[i],event=i) for i in 1:2]
    direct=T.run_preservation(method,alias_needs,alias_strategies).proof
    @test direct.status==:verified && direct.solution.program.quantifier==:any
    @test direct.solution.program.left==("action","id") && direct.solution.program.right==("available",)
    alternate=merge(direct.solution,(program=merge(direct.solution.program,(left=("alias",),)),))
    @test T.check_preservation_program(alternate,alias_needs,alias_strategies)
    @test !T.check_preservation_program(alternate,alias_needs,[(;available=[2],menu=[1],event=1),alias_strategies[2]])
    @test !T.check_preservation_program(alternate,alias_needs,[(;available=[1],menu=[1,2],event=1),alias_strategies[2]])
    @test !T.check_preservation_program(alternate,needs[1:2],alias_strategies)
    bad=deepcopy(alternate)
    push!(bad.cover.requirements[1].columns,3)
    @test !T.check_preservation_program(bad,alias_needs,alias_strategies)
    @test T.discover_preservation(method,alias_needs,alias_strategies).result==
        T.preservation_problem(alias_needs,alias_strategies)
    T.invalidate_dependents!(index,["first"])
    @test T.discover_cover_method(T.available_discovery_sources(index,[])).status==:insufficient_sources
end

@testset "不同生成路径复用计算但独立撤销" begin
    T=TddESCat
    f=(;question="problem",catalog="language",sources=[(;event="e",before="base")],tested=Dict{String,NamedTuple}())
    function derive(method)
        term=Dict("kind"=>"ApplyMethod","method"=>method)
        image=(;program="same",method_applications=[(;root=1,term)])
        path=T.generation_path(f,image,(;operator=3,arguments=[term]))
        return merge(image,(generation_paths=NamedTuple[path],))
    end
    a,b=derive("a"),derive("b")
    @test !T.remember_generation!(f,a)
    T.store_generation_result!(f,a,(;score=1))
    @test T.remember_generation!(f,b)
    @test T.remember_generation!(f,b)
    @test length(f.tested["same"].generation_paths)==2
    @test only(T.live_generation_paths(f.tested["same"],["a"])).methods==["b"]
    @test isempty(T.live_generation_paths(f.tested["same"],["b","a"]))
    changes=NamedTuple[]
    cache=merge(f,(tested=copy(f.tested),))
    T.revalidate_generation_cache!(cache,Set(["a"]),changes)
    @test cache.tested["same"].score==1
    @test only(changes).kept==[only(b.generation_paths).definition]
    both=merge(a,(generation_paths=[a.generation_paths;b.generation_paths],))
    @test T.revalidate_generation(both,Set(["a"]),changes,:candidate).method_applications==b.method_applications
    @test isnothing(T.revalidate_generation(both,Set(["base"]),changes,:candidate))
    T.revalidate_generation_cache!(cache,Set(["b"]),changes)
    @test isempty(cache.tested) && isempty(last(changes).kept)
    @test isempty(T.live_generation_paths(f.tested["same"],["e"]))
    T.store_generation_result!(f,b,(;score=2))
    @test f.tested["same"].score==2 && length(f.tested["same"].generation_paths)==2
    task=(;front=f,seeds=NamedTuple[])
    Base.ScopedValues.with(T.DISCOVERY_TRACES=>Dict{Symbol,NamedTuple}()) do
        T.queue_output_seeds!(task,[(;program="z"),(;program="y"),(;program="z")])
    end
    @test [r.program for r in task.seeds]==["z","y"]
end

@testset "联合角色绑定保留不可同时实现的局部端口" begin
    T=TddESCat
    bindings=[((1,1),(3,1)),((3,1),(5,1))]
    geometry=(;cases=[(;origin=first(b),forecast="unread") for b in bindings])
    witness=T.role_probe_obligation(geometry,bindings)
    @test witness.reason=="joint_port_conflict"
    @test witness.probe.ports==[1,2] && witness.probe.requested ∉ bindings
    @test all(t->t in bindings,witness.probe.admissible)
    wide=[ntuple(j->j<=2 ? (i,j) : (0,j),18) for i in 1:80]
    cases=[(;origin=first(b),forecast="predicted") for b in wide]
    found=T.role_probe_obligation((;cases),wide)
    @test found.reason=="joint_port_conflict" && found.probe.ports==[1,2]
    @test found.probe.requested ∉ found.probe.admissible
    @test length(found.probe.bindings)==80 && length(found.probe.deletion)==3
    for n in 1:14
        domain=[(i & 1, (i>>1)&1, (i>>2)&1) for i in 0:7 if isodd(n>>i)]
        for row in ((1,0,1),(0,1,0),(1,1,1))
            p=T.finite_role_probe(domain,row)
            if row in domain
                @test isnothing(p)
            else
                @test p.requested ∉ p.admissible
                @test all(enumerate(p.ports)) do (i,col)
                    w=p.deletion[i+1]
                    w.omitted==i+1 && w.assignment in domain &&
                        all(k->(w.assignment[k]!=row[k])==(k==col),p.ports)
                end
            end
        end
    end
end

@testset "有序差分上条件修订与计数读数的独立证据" begin
    T=TddESCat
    obs=(;state="NOT_FINISHED",levels_completed=0,available_actions=(1,2))
    edits=T.ReceiptWindow((2,3),(2,3),:aligned,[0,0,1,2,0,1,1,2,1,0,1,2,2,1,1,3])
    function capture(i)
        traces=Dict{Symbol,NamedTuple}()
        pattern=T.ReceiptPattern("s$i","s$(i-1)",0,:continuous,[edits],obs,obs)
        T.receipt_cover_traces!(traces,pattern)
        T.publish_discovery_traces!(index,traces,"s$i")
    end
    index=T.DependencyIndex()
    groups=Dict("s$i"=>"group-$i" for i in 0:4)
    @test length(capture(1))==2
    @test length(T.available_discovery_sources(index,[];groups))==1
    @test length(capture(2))==2
    @test length(capture(3))==2
    @test isempty(capture(3))
    traces=T.available_discovery_sources(index,[];groups)
    @test length(traces)==2 && isempty(intersect(traces[1].reads,traces[2].reads))
    @test length(traces[1].proof.selected)==1 && length(traces[2].proof.selected)==2
    @test T.discover_cover_method(traces).status==:generated
    @test length(T.available_discovery_sources(index,["s0"];groups))==1
    groups["s0"]=groups["s3"]="same"
    @test length(T.available_discovery_sources(index,[];groups))==1
    @test length(capture(4))==2
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(index))))
    pair=T.available_discovery_sources(restored,[];groups)
    @test [s.event for s in pair]==["s2","s4"]
    @test length(T.available_discovery_sources(restored,["s2"];groups))==1
    T.invalidate_dependents!(restored,["s0"])
    @test T.available_discovery_sources(restored,[];groups)==pair
    T.invalidate_dependents!(restored,["s2"])
    @test length(T.available_discovery_sources(restored,[];groups))==1
end
