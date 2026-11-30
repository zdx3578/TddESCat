using Test, Random, TddESCat
const V = TddESCat

function exercise_costed_consumers(store)
    # Both byte choices are presented to the actual recovery decoder.
    flat = fill(UInt8(11),8192)
    noise = rand(MersenneTwister(319),UInt8,8192)
    for source in (flat,noise,flat)
        owner = V.parse_json(V.JSON.json(V.write_cognitive_owner(store,source)))
        @test V.read_cognitive_owner(store,owner)==source
    end

    s = Dict{String,Any}("schema_version"=>3,"signature_id"=>"scoped-cost",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    unary = [("Integer","before")]
    a = V.relation_atom!(s,"a",unary)
    projection = V.relation_project!(s,a,[0])
    both = V.relation_join!(s,projection,projection;shared=[(0,0)],output=[0])
    e = V.RelationEvaluation(V.RelationScope("game","receipt","roles","public","before"),Dict("observed"=>1),2)
    V.observe_relation!(e,"a",unary,[(i,) for i in (1,3,5)];event_reads=["observed"],domain_complete=false)
    for _ in 1:2
        answer=V.evaluate_relation(both.term,e,s;slots=["SceneBefore"])
        @test Set(keys(answer.rows))==Set([(1,),(3,),(5,)])
        @test V.relation_member(answer,(2,))==V.unknown_truth
        @test all(V.relation_support(e,w).events==Set(["observed"]) for w in values(answer.rows))
    end
    V.withdraw_relation_premises!(e,["observed"])
    changed=V.evaluate_relation(both.term,e,s;slots=["SceneBefore"])
    @test isempty(changed.rows) && V.relation_member(changed,(3,))==V.unknown_truth

    worker=V.ComputeWorker(Cmd([joinpath(@__DIR__,"..","..","target","release","factor-kernel")]))
    try
        memo=Dict()
        function role(x,y,c,event)
            pixels=zeros(UInt8,8,8)
            pixels[y+1,x+1]=c
            proposal=(;tests=[(;scope=:bound,fragments=[(family=:pigment,basis=V.ColorCell[(x,y,4)])])])
            V.role_factor_proof!(worker,proposal,(frames=[pixels],),event;memo)
        end
        @test role(2,1,4,"first").value["entailed"] === true
        moved=role(3,2,4,"second")
        @test moved.value["entailed"] === true && moved.receipt=="second"
        @test role(3,2,5,"changed").value["entailed"] === false
    finally
        close(worker)
    end

    function example(colors,id,value)
        frame=permutedims(hcat(UInt8.(colors),UInt8.(colors)))
        shape=only(g for g in V.color_components(frame).groups if first(g)[3]==4)
        return V.AssociationExample(V.MotionExample(id,"pre-"*id,1,frame,frame,Int[]),
            V.MotionBinding(shape,V.anchor(shape)),value)
    end
    src=example([4,2,9,3,7],"seen",V.proven)
    competitor=example([4,2,3,9,7],"counter",V.disproven)
    held=example([7,3,9,2,4],"new",V.proven)
    predicate=V.construct_relation([src,competitor])
    seen=V.GuardQueryFrame("held",held.sample.before)
    for _ in 1:2
        outcomes=V.relation_predictions(predicate,held.sample.before,held.binding,seen)
        @test Set(keys(outcomes))==Set(predicate.candidates)
        @test all(o->o.verdict==V.proven,values(outcomes))
    end
    @test V.evaluate_predicate(predicate,competitor.sample.before,competitor.binding,(0,0),Int[])==V.disproven

    # A real shared expansion must preserve argument sharing and full action
    # order. Mutating a consumer's result cannot change the saved definition.
    p=V.wire_parameter(0)
    body=V.wire_call("sequence",[p,V.wire_call("emit",[p]),p])
    macro_id="learned-step"
    library=Dict(macro_id=>Dict("semantic_digest"=>V.semantic_hash(body),"body"=>body))
    x=V.wire_const("Integer",3)
    term=V.wire_call(macro_id,[x])
    expected=V.wire_call("sequence",[x,V.wire_call("emit",[x]),x])
    reuse=Dict()
    initial=V.expand_library_term(term,library;memo=reuse)
    second=V.expand_library_term(term,library;memo=reuse)
    @test initial==expected && second==expected
    initial["args"]=Any[]
    second["args"]=Any[]
    @test V.expand_library_term(term,library;memo=reuse)==expected

    group=Set(1:4)
    commands=Dict(1=>Set([1]),2=>Set([1]),3=>Set{Int}(),4=>Set{Int}())
    effects=Dict((1,1)=>V.SuccessorScope(Set([3]),V.proven,true,Set(["r1"])),
        (2,1)=>V.SuccessorScope(Set([4]),V.proven,true,Set(["r2"])))
    obs=Dict(s=>Set([s<3 ? "start" : "goal"]) for s in group)
    model=V.PlanningModel(group,commands,effects,obs,Dict("r1"=>"1","r2"=>"1"))
    plan=V.solve_policy(model,Set([1,2]),Set([3,4]);depth=1)
    @test plan.policy.action==1 && V.finite_policy_certificate(model,plan.policy,Set([1,2]),Set([3,4]))
    @test plan.abstraction.status==:qualified
    model.versions["r1"]="2"
    @test V.revalidate_policy(model,plan.policy,Set([1,2]))=="dependency_changed"

    atoms=V.RecentAction.(1:3)
    refs=["r-$i" for i in 1:5]
    for clauses in ([[1,2],[1,2],[1,2],[2,3]],[[1],[2],[1,3],[2,3]])
        value(p,i)=i==1 ? V.proven : p.id in clauses[i-1] ? V.disproven : V.unknown_truth
        actual=V.search_guards(refs,[1],2:5,atoms,value)
        covers(ids)=all(c->!isdisjoint(c,ids),clauses)
        ids(mask)=Set(i for i in 1:3 if !iszero(mask & (1<<(i-1))))
        oracle=Set(Tuple(sort!(collect(set))) for set in ids.(0:7) if covers(set) &&
            all(q->!covers(setdiff(set,[q])),set))
        @test Set(Tuple(sort!([p.id for p in ps])) for ps in V.guard_alternatives(actual.atoms))==oracle
        @test actual.excluded==refs[2:5]
    end
end

@testset "Seven physical consumers preserve live sources and report independent costs" begin
    mktempdir() do directory
        V.with_run(directory) do store
            exercise_costed_consumers(store)
            # A changed dependency or unresolved semantic equality reopens the
            # choice. A counterexample never changes the baseline result.
            prior=V.compression_choice(:search,"test/reopen",["r1"],()->[1,1],()->[1],
                (a,b)->Set(a)==Set(b);objective=:stored_bytes,consumer="check",size_cost=(a,b)->(length(a),length(b)))
            @test prior.alternate
            pending=V.compression_choice(:search,"test/reopen",["r2"],()->[1,2],()->[1],
                (a,b)->nothing;objective=:stored_bytes,consumer="check",size_cost=(a,b)->(length(a),length(b)))
            @test !pending.alternate && pending.value==[1,2]
            refusal=V.compression_choice(:search,"test/reopen",["r2"],()->[1,2],()->[1],
                (a,b)->Set(a)==Set(b);objective=:stored_bytes,consumer="check",size_cost=(a,b)->(length(a),length(b)))
            @test !refusal.alternate
            expired=V.compression_choice(:algebra,"test/expired",["closed"],()->nothing,()->error("expired handle"),
                (a,b)->error("expired comparison");current=()->false,consumer="check")
            @test !expired.alternate && isnothing(expired.value)
        end
        archived=V.read_json(only(readdir(joinpath(directory,"learning","compression");join=true)))
        @test V.read_compression_decisions(V.RunStore(directory))==archived["decisions"]
        rows=filter(r->r["consumer"]!="check",archived["decisions"])
        @test Set(r["kind"] for r in rows)==Set(["raw","relation","algebra","semantic","program","state","search"])
        @test all(r->!isempty(r["reads"]) && r["uses"]>=1 && r["verification_ns"]>=0,rows)
        @test all(r->r["status"]!="materialized" || r["alternative"]<r["baseline"],rows)
        @test all(r->r["status"]!="retained_source" || r["alternative"]>=r["baseline"],rows)
        @test any(r->r["kind"]=="raw" && r["status"]=="materialized",rows)
        @test any(r->r["kind"]=="search" && r["status"]=="materialized",rows)
        @test any(r->r["status"]=="refuted" && "pending" in r["history"] && r["scope"]=="test/reopen",archived["decisions"])
        @test all(m->m["requests"]>0 && m["inclusive_ns"]>=0,values(archived["monitoring"]))
        published=V.read_json(only(readdir(joinpath(directory,"learning","compression-publication");join=true)))
        @test published["stored_bytes"]==filesize(only(readdir(joinpath(directory,"learning","compression");join=true)))
        # Both arms use the same writer lock, public workflow, seeded input,
        # real algebra worker and independent semantic assertions. Alternating
        # after a warm-up exposes the cost of continuous observation itself.
        function run_arm(enabled)
            mktempdir() do d
                measured=@timed Base.ScopedValues.with(V.MEASURE_COMPRESSION=>enabled) do
                    V.with_run(exercise_costed_consumers,d)
                end
                bytes=sum((filesize(joinpath(path,f)) for (path,_,fs) in walkdir(d) for f in fs);init=0)
                return (;enabled,elapsed_ns=V.compression_ns(measured),allocated=measured.bytes,stored_bytes=bytes)
            end
        end
        run_arm(false)
        paired = [run_arm(enabled) for (a,b) in ((false,true),(true,false)) for enabled in (a,b)]
        if !isempty(ARGS)
            V.atomic_json(first(ARGS),merge(archived,Dict("publication"=>published,"paired_workload"=>paired)))
        end
        println(V.JSON.json((;paired_workload=paired,publication=published)))
        for kind in sort!(unique([r["kind"] for r in rows]))
            section=filter(r->r["kind"]==kind,rows)
            println(V.JSON.json((;kind,units=unique([r["objective"] for r in section]),trials=length(section),
                retained=count(r->r["status"]=="retained_source",section),
                materialized=count(r->r["status"]=="materialized",section),
                measured_difference=[r["baseline"]-r["alternative"] for r in section])))
        end
    end
end
