using Test, TddESCat

@testset "有限视图的双行证伪和守卫改写" begin
    TC = TddESCat
    worker = TC.ComputeWorker(TC.native_compute_worker_command())
    try
        s=[(features=[true],expected=true),(features=[false],expected=false)]
        @test TC.constraint_determinacy!(worker,"inputs",s).status=="determined"
        @test TC.constraint_determinacy!(worker,"inputs",NamedTuple[]).status=="empty_domain"
        @test TC.constraint_determinacy!(worker,"inputs",[(features=[nothing],expected=false)]).status=="unreadable"
        conflict=[(features=Bool[],expected=true),(features=Bool[],expected=false)]
        pair=TC.constraint_determinacy!(worker,"inputs",conflict)
        @test pair.status=="insufficient" && Set([pair.left,pair.right])==Set([1,2])
        guard=TC.constraint_variable("x")
        @test TC.constraint_guard_rewrite!(worker,"inputs",[(features=[nothing],expected=false)],
            ["x"],Set(["x"]),guard).status=="unreadable"
        @test TC.constraint_guard_rewrite!(worker,"inputs",s,["x"],Set(["x"]),guard).status=="verified"
        @test TC.constraint_guard_rewrite!(worker,"inputs",s,["x"],Set(["x"]),
            TC.constraint_term("not",guard)).status=="counterexample"

        # Abstract symbols only. Neither events nor environment interactions are supplied.
        symbol(k) = Dict(TC.semantic_hash(k)=>k)
        a = symbol((kind="previous_command",value=(1,2,3)))
        b = symbol((kind="previous_command",value=(1,3,2)))
        c = symbol((kind="previous_command",value=(1,4,5)))
        result=TC.typed_policy_guard(worker,[a,a],[b,b],"inputs")
        @test result["determinacy"]["version"]==2
        @test result["determinacy"]["initial"]["status"]=="insufficient"
        @test result["determinacy"]["refined"]["status"]=="determined"
        history=result["determinacy"]["history"]
        @test history["cover"]["status"]=="covered"
        @test history["cover"]["selected"]==[1] && length(result["atoms"])==1
        @test only(history["cover"]["deletion"])["source"]==[1,2]
        @test TC.policy_guard_value(result,a)===true
        @test TC.policy_guard_value(result,b)===false
        @test TC.policy_guard_value(result,c)===nothing
        @test TC.typed_policy_guard(worker,[a,a],[b,c],"inputs")===nothing
        original=deepcopy(result)
        original["determinacy"]["version"]=1
        delete!(original["determinacy"],"history")
        @test TC.policy_guard_value(original,c)===false
        @test TC.policy_guard_value(result,Dict())===nothing
        @test TC.typed_policy_guard(worker,[a,b],[b,b],"inputs")===nothing
        @test TC.typed_policy_guard(worker,[a,a],[a,b],"inputs")===nothing
        @test TC.typed_policy_guard(worker,[a,a],[Dict(),Dict()],"inputs")===nothing
        x,y = symbol((kind="p",)),symbol((kind="q",))
        base=TC.typed_policy_guard(worker,[x,x],[y,y],"inputs")
        @test base["determinacy"]["refined"]===nothing
        @test base["determinacy"]["history"]===nothing
        @test TC.policy_guard_value(base,x)===true
    finally
        close(worker)
    end
    pending=TC.constraint_determinacy!(worker,"inputs",[(features=[true],expected=false)])
    @test pending==(;status="pending",stage="domain",reason="invalidated")
end

@testset "必要补读保留所有同视图反例与删项证人" begin
    rows=[(;features=[v],expected=y) for (v,y) in
        [(true,true),(true,false),(true,false),(false,true),(false,false),(true,true)]]
    commands=[(1,i,0) for i in [1,2,3,3,4,1]]
    history=TddESCat.constraint_command_cover(rows,commands)
    cover=history.cover
    @test cover.status==:covered && cover.selected==[1,3]
    @test [r.source for r in cover.requirements]==[(1,2),(1,3),(4,5),(2,6),(3,6)]
    @test cover.deletion==[(column=1,source=(1,2)),(column=3,source=(4,5))]
    commands[5]=commands[4]
    blocked=TddESCat.constraint_command_cover(rows,commands).cover
    @test blocked.status==:unseparated && blocked.unresolved==[(4,5)]
    @test isempty(blocked.selected) && isempty(blocked.deletion)
    @test TddESCat.constraint_command_cover(rows,fill(nothing,length(rows)))===nothing
    @test TddESCat.constraint_command_cover([(;features=[nothing],expected=true)],commands[1:1])===nothing
end
