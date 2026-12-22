using TddESCat,Test

@testset "联合冲突在删项搜索中断后保留全部待查分支、读数和回执身份" begin
    T=TddESCat
    actions=Dict(i=>Set([(6,i,2)]) for i in 1:17)
    states=Set(keys(actions))
    labels=Dict(i=>Set([string(i)]) for i in states)
    effects=Dict((i,a)=>T.SuccessorScope(Set([i]),T.proven,true,Set(["source"])) for (i,group) in actions for a in group)
    model=T.PlanningModel(states,actions,effects,labels,Dict("source"=>"a"))
    view=(;rho=Dict((s,3)=>commands for (s,commands) in actions),alpha=Dict(s=>1 for s in states),
        reads=["source"],labels=Dict(string(s)=>1 for s in states))
    node=(;belief=Set([1]),action=3,branches=Dict())
    memory=T.ProjectionMemory()
    function step(memory)
        context=(target="task",proof=()->T.planning_wire(model,states,Set{Int}(),nothing),cursors=memory.lift_cursors)
        rows=NamedTuple[]
        isnothing(T.lift_abstract_policy(model,view,node,states;lift_context=context,on_revision=w->push!(rows,w))) ||
            error("Conflicting actions wrongly lifted")
        q=only(rows).query.lift_family
        return T.parse_json(T.JSON.json((;goal="task",gap=(reason="joint_lift_conflict",query=q))))
    end
    ledger=Any[step(memory)]
    @test isempty(memory.lift_cursors)
    r=first(ledger)["gap"]["query"]
    @test r["status"]=="work_limit" && r["search"]["slices"]==1
    T.settle_lift_searches!(memory,ledger)
    initial=deepcopy(memory)
    model.versions["source"]="b"
    changed=step(memory)["gap"]["query"]
    @test changed["search"]["slices"]==1 && changed["search"]["identity"]!=r["search"]["identity"]
    model.versions["source"]="a"
    while !isempty(memory.lift_cursors)
        memory=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(memory))))
        row=step(memory)
        q=row["gap"]["query"]
        @test q["search"]["slices"]==length(ledger)+1
        @test q["examined"]>=r["examined"] && q["examined"]<=r["examined"]+128
        push!(ledger,row)
        T.settle_lift_searches!(memory,[row])
        r=q
    end
    full=T.lift_obstruction_family(actions;limit=100000,source="full")
    @test r["status"]=="closed" && length(r["cores"])==binomial(17,2)
    @test r["examined"]==153 && length(ledger)==2
    @test r["examined"]==full.examined && r["cores"]==T.parse_json(T.JSON.json(full.cores))
    broken=only(values(initial.lift_cursors))
    pop!(broken["body"]["pending"])
    @test_throws ErrorException step(initial)
    @test_throws ErrorException T.lift_obstruction_family(actions;resume=first(ledger)["gap"]["query"]["search"]["cursor"])
    haskey(ENV,"TDDE_LIFT_CURSOR") && write(ENV["TDDE_LIFT_CURSOR"],T.JSON.json(ledger))
end

@testset "每次只准一次新读取，接续不重复查询且覆盖多个最小失败集" begin
    T=TddESCat
    seen=Set{Tuple}()
    function inspect(cell)
        key=Tuple(cell)
        @test key ∉ seen
        push!(seen,key)
        return any(c->issubset(c,cell),[[1,2,3],[3,4],[2,4,5]]) ? :conflict : :solved
    end
    function run()
        resume=nothing
        while true
            rows=T.policy_core_family(inspect,1:6;limit=1,resume,identity="original",retain=true)
            rows.status==:closed && return rows
            @test rows.status==:work_limit
            resume=rows.cursor
        end
    end
    done=run()
    @test sort(done.cores)==[[1,2,3],[2,4,5],[3,4]]
    @test length(seen)==done.examined
end

@testset "按首个缺项拆开的分支与四状态逐子集穷举一致" begin
    T=TddESCat
    subsets=[[s for s in 1:4 if !iszero(bits & 1<<(s-1))] for bits in 1:15]
    choices=[Set(a for a in 1:3 if !iszero(bits & 1<<(a-1))) for bits in 0:7]
    function check(sets)
        bad(g)=isempty(reduce(intersect,(sets[s] for s in g)))
        minimal(g)=bad(g) && (length(g)==1 || all(s->!bad(setdiff(g,[s])),g))
        family=T.lift_obstruction_family(Dict(i=>sets[i] for i in 1:4);source="scoped")
        family.status==:closed && sort!([c.core for c in family.cores])==sort!(filter(minimal,subsets))
    end
    @test all(check,Iterators.product(choices,choices,choices,choices))
end
