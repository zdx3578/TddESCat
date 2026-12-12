using Test, TddESCat

@testset "同一守卫保留不同来源，合取时才选互斥证书" begin
    choose=TddESCat.guard_parent_certificate
    first_proof=(;certificate="a",reads=["x","y"])
    second=(;certificate="b",reads=["u","v"])
    third=(;certificate="c",reads=["z","w"])
    operand=(;first_proof...,origins=[first_proof,second,third])
    uses(keys...)=Dict("reads"=>collect(keys))
    @test choose(operand,[nothing,nothing])=="a"
    @test choose(operand,[nothing,uses("y")])=="b"
    @test choose(operand,[uses("u"),uses("x")])=="c"
    @test isnothing(choose(operand,[uses("u","x","w")]))
    @test isnothing(choose(operand,[uses()]))
    @test choose(first_proof,[uses("u")])=="a"
    @test isnothing(choose(first_proof,[uses("x")]))
    @test isnothing(choose((;certificate="unread"),[uses("x")]))
end

@testset "计数描述的闭包、删项反例与未读行" begin
    G=TddESCat
    counts=[[1,2,0,1],[1,2,0,2],[2,2,0,3],[1,3,0,1],[1,2,1,1],nothing]
    pattern=G.count_guard_pattern(counts,[1,2],[3,4,5])
    @test pattern.concept==(extent=[1,2],intent=[1,2,3],possible=[1,2,6])
    @test pattern.cover.selected==[1,2,3]
    @test pattern.cover.deletion==[(;column=j,source=j+2) for j in 1:3]
    @test isnothing(G.count_guard_pattern(counts,[1,2],[3,6]))
    @test isnothing(G.count_guard_pattern(counts,[1,6],[3,4]))
    @test isnothing(G.count_guard_pattern(counts,[1,2],[3,4,1]))
    @test isnothing(G.count_guard_pattern(counts,[1,2],[3,3]))
    for (membership,count_subject) in ((false,false),(false,true),(true,true))
        signature=Dict{String,Any}("sorts"=>Any[],"operators"=>Any[])
        q=G.count_conjunction!(signature,4,pattern;membership,count_subject)
        @test G.query_columns(signature,q.sort)==[G.BEFORE_ROLE_COLUMN]
        descriptors=Dict(o["symbol"]=>o["descriptor"] for o in signature["operators"])
        @test descriptors[q.term.name]["layout"]["shared"]==[(0,0)]
        atoms=Set(d["layout"]["name"] for d in values(descriptors) if d["kind"]=="Atom")
        @test (membership ? "member-4" : "adjacent-4") in atoms
        @test ("count-domain-4" in atoms)==count_subject
    end
end

@testset "有序的多参数联合替换与可续位置" begin
    G=TddESCat
    options=[["a","b","c"] for _ in 1:3]
    sources=[fill("a",3),fill("b",3)]
    singles=Set(Tuple(i==p ? name : source[i] for i in 1:3)
        for source in sources for p in eachindex(options) for name in options[p])
    expected=[b for b in Iterators.product(options...) if b ∉ singles]
    first_batch=G.guard_joint_prefix(options,singles,0,2)
    @test first_batch.bindings==expected[1:2] && !first_batch.exhausted
    method="method_"*G.semantic_hash(sources)
    identity=G.guard_joint_identity("letters",1,method,sources,options)
    @test identity!=G.guard_joint_identity("letters",2,method,sources,options)
    @test identity!=G.guard_joint_identity("letters",1,method,sources,reverse.(options))
    positions=Dict(method=>(identity,length(first_batch.bindings)))
    checkpoint=G.guard_binding_checkpoint(positions)
    resumed=G.restore_guard_bindings!(empty(positions),checkpoint)
    @test resumed==positions
    @test_throws ErrorException G.restore_guard_bindings!(resumed,checkpoint)
    second_batch=G.guard_joint_prefix(options,singles,resumed[method][2],2)
    @test second_batch.bindings==expected[1:4] && !second_batch.exhausted
    domain=Dict("inputs"=>["Integer"],"output"=>"Set")
    registry=Dict(k=>domain for k in options[1])
    methods=Dict(method=>Dict("id"=>method,"bindings"=>sources,"parameters"=>fill(domain,3)))
    fit=G.guard_generation([(;active=[methods[method]])],"letters",1)
    fresh=@view second_batch.bindings[3:end]
    @test G.order_guard_bindings!(fit,method,fresh,();joint=true)==expected[3:4]
    for i in (1,2,4,3)
        trace=G.construction_method_call(method,collect(expected[i]))
        marker=Dict("position"=>i,"kind"=>i<=2 ? "recheck" : "new")
        proposal=G.propose_guard!(fit,join(expected[i]),4,"first_generation";trace,joint_binding=marker)
        @test G.guard_application(proposal,1,trace,[])["generation"]["joint_binding"]==marker
    end
    block=Dict("method"=>method,"identity"=>identity,"sources"=>sources,"options"=>options,
               "previous"=>2,"work"=>2,"position"=>4,"attempted"=>[1,2,3,4],"exhausted"=>false)
    schedule=Dict("method"=>method,"joint"=>true,"attempted"=>[3,4],"order"=>[2,1])
    serial=Dict("scope"=>"letters","port"=>1,"available"=>[method],"proposals"=>fit.proposals,
                "joint_bindings"=>Dict("version"=>2,"blocks"=>[block]),"search"=>Dict("schedules"=>[schedule]))
    @test isnothing(G.verify_guard_binding_ports(serial,methods,registry))
    fit.proposals[1]["joint_binding"]["kind"]="new"
    @test_throws ErrorException G.verify_guard_binding_ports(serial,methods,registry)
    complete=G.guard_joint_prefix(options,singles,4,length(expected))
    @test complete.bindings==expected && complete.exhausted
    @test_throws ErrorException G.guard_joint_prefix(options,singles,length(expected)+1,1)
    wide=G.guard_joint_prefix(fill(["a","b"],80),Set{Tuple}(),0,2)
    @test !wide.exhausted && first.(wide.bindings)==["a","b"]
end

@testset "父谓词的独立反例约束后代生成" begin
    # Pure predicates on integers. No public receipt, trial or game state.
    G=TddESCat
    numbers=collect(-8:8)
    port=Dict("inputs"=>["Integer"],"output"=>"Set")
    registry=Dict{String,Any}(name=>port for name in ("even","odd","third","positive"))
    registry["intersect"]=Dict("inputs"=>["Set","Set"],"output"=>"Set","descriptor"=>Dict("kind"=>"Join"))
    parameter=G.wire_parameter(0)
    parent=Dict{String,Any}("id"=>"select","header"=>"guard_integer","parameters"=>[port],
        "reads"=>["integer-domain"],"questions"=>["selection"],"body"=>G.wire_call(1,[parameter]))
    methods=Dict("select"=>parent)
    positive=G.wire_call("positive",[parameter])
    truth(v)=v ? G.proven : G.disproven
    function derivation(predicate,name)
        primary=predicate.(numbers)
        secondary=numbers .> 0
        negative=findall(.!(primary .& secondary))
        omitted=G.guard_join_omissions(truth.(primary),truth.(secondary),negative)
        @test all(i->primary[i]!=secondary[i],omitted)
        trace=G.wire_call("intersect",[G.construction_method_call("select",[name]),positive])
        wire=G.expand_construction_calls(trace,methods,registry,parent["header"])
        repair=Dict("port"=>1,"scope"=>name,"omissions"=>numbers[omitted])
        return (;ref=name,question=name,header=parent["header"],reads=[name],wires=[wire],traces=[trace],
            lengths=[ncodeunits(G.canonical_bytes(trace))],params=["Integer"],repair)
    end
    left,right=derivation(iseven,"even"),derivation(isodd,"odd")
    @test isnothing(G.guard_join_omissions([G.unknown_truth,G.proven],[G.proven,G.disproven],[1,2]))
    learn(other)=G.learn_construction_method(left,1,other,1,registry,methods)
    @test isnothing(learn(merge(right,(reads=left.reads,))))
    @test isnothing(learn(merge(right,(repair=nothing,))))
    @test isnothing(learn(merge(right,(repair=left.repair,))))
    rule=learn(right)
    @test rule.saved<0 && rule.method["repair"]["sources"]==[left.repair,right.repair]
    child=rule.method
    methods[child["id"]]=child
    new_term=G.construction_method_call(child["id"],["third"])
    @test G.expand_construction_calls(new_term,methods,registry,parent["header"])==
        G.wire_call("intersect",[G.wire_call("third",[parameter]),positive])
    primary=map(x->iszero(x%3),numbers)
    secondary=numbers .> 0
    negative=findall(.!(primary .& secondary))
    transfer(origin)=G.guard_transfer_witnesses(truth.(primary[negative]),truth.(secondary[negative]),negative,origin)
    @test transfer(identity)["status"]=="witnessed"
    @test numbers[transfer(identity)["omissions"]]==[1,-6]
    @test transfer(_->0)["status"]=="unproven"
    @test isnothing(G.guard_transfer_witnesses([G.proven],[G.disproven],[3],identity)["omissions"])
    @test issubset(["integer-domain","even","odd"],child["reads"])
    @test G.independent_guard_repair([child["id"]],methods,"third",1)
    @test !G.independent_guard_repair([child["id"]],methods,"third",2)
    @test !G.independent_guard_repair([child["id"]],methods,"odd",1)
    nested=Dict("id"=>"nested","body"=>G.wire_call("intersect",[new_term,positive]))
    methods["nested"]=nested
    @test G.guard_repair_dependencies(nested,methods)==sort([child["id"],"nested"])
    language=(;methods=collect(values(methods)))
    groups=[(;active=language.methods)]
    fresh,policy=G.applicable_guard_repairs(groups,language,"third",1,nothing)
    @test length(only(fresh).active)==3 && isempty(policy.failures)
    generation=G.guard_generation(fresh,"third",1;repairs=policy)
    proposal=G.propose_guard!(generation,"(intersect (third x) (positive x))",4,"first_generation";trace=new_term)
    proposal["repair_transfer"]=transfer(identity)
    @test G.guard_application(proposal,1,new_term,child["reads"])["generation"]["repair_transfer"]==transfer(identity)
    # A contrary predicate result also disqualifies the enclosing method.
    contrary=(;status="refuted",method=child["id"],sequence=1,query="divisibility")
    lineage=G.guard_repair_dependencies(nested,methods)
    @test !G.guard_transfer_credit(transfer(identity),[contrary],lineage,2)
    @test G.guard_transfer_credit(transfer(identity),[contrary],lineage,1)
    @test !G.guard_transfer_credit(transfer(_->0),(),lineage,1)
    failures=(;records=[contrary],sequence=1,cutoff="integers")
    remaining,policy=G.applicable_guard_repairs(groups,language,"third",1,failures)
    @test only(only(remaining).active)==parent && policy.failures==[contrary]
end

@testset "守卫方法的首创归因与三值反例" begin
    # Pure Boolean predicates over integers. No game, dispatch or receipt.
    G=TddESCat
    groups=[(;active=[Dict("id"=>"parity")])]
    history=G.guard_generation(groups,"even",1)
    expected=[(;verdict=iseven(i) ? G.proven : G.disproven) for i in 1:4]
    ordinary=G.propose_guard!(history,"(even x)",4,"ordinary";generator="predicate")
    G.judge_guard!(history,ordinary,expected,eachindex(expected)) do
        [(;verdict=e.verdict,witness=nothing) for e in expected]
    end
    trace=G.construction_method_call("parity",["even"])
    for kind in ("definition_compression","equivalent_source")
        proposal=G.propose_guard!(history,"(even x)",4,kind;trace)
        proposal["outcome"]="reused"
        attribution=G.guard_application(proposal,1,trace,[])["generation"]
        @test attribution["first"]==1 && attribution["order"]>1 && attribution["kind"]==kind
    end
    for unknown_only in (true,false)
        program=unknown_only ? "(partial-even x)" : "(partial-odd x)"
        proposal=G.propose_guard!(history,program,4,"first_generation";trace)
        G.judge_guard!(history,proposal,expected,eachindex(expected)) do
            [(;verdict=i==1 ? G.unknown_truth : iseven(i)==unknown_only ? G.proven : G.disproven,
               witness=nothing) for i in eachindex(expected)]
        end
        @test proposal["first"]==proposal["order"]
        @test proposal["unknown"]["index"]==1
        @test proposal["outcome"]==(unknown_only ? "unknown" : "counterexample")
        @test unknown_only || proposal["counterexample"]["index"]==2
    end
    record=G.guard_generation_record(history)
    @test record["version"]==1 && record["proposals"][1]["outcome"]=="supported"
end

@testset "守卫首次命中按实际求值计时，时钟不进语义身份" begin
    G=TddESCat
    groups=[(;active=[Dict("id"=>"parity")])]
    meter=G.guard_cost_meter()
    fit=G.guard_generation(groups,"even",1;meter)
    G.guard_maintenance!(fit,"eligibility",0)
    expected=[(;verdict=iseven(i) ? G.proven : G.disproven) for i in 1:4]
    test(term,predicate)=begin
        proposal=G.propose_guard!(fit,term,4,"first_generation";trace=G.construction_method_call("parity",[term]))
        G.judge_guard!(fit,proposal,expected,eachindex(expected)) do
            [(;verdict=predicate(i) ? G.proven : G.disproven,witness=nothing) for i in eachindex(expected)]
        end
    end
    test("odd",isodd)
    G.guard_maintenance!(fit,"ordering",G.guard_clock(meter);method="parity")
    block=(;method="parity",default=[("even",),("odd",)],order=[2,1],sources=[],attempted=[2,3],start=2)
    push!(fit.schedules,block)
    equivalent=G.propose_guard!(fit,"odd",4,"equivalent_source";trace=G.construction_method_call("parity",["odd"]))
    equivalent["outcome"]="reused"
    test("even",iseven)
    record=G.finish_guard_generation!(fit)
    cost=G.guard_cost_summary(record,meter)
    @test cost.first.order==3 && cost.first.evaluations==2
    @test only(cost.blocks).first.evaluations==1
    @test cost.first.elapsed_ns==last(meter.evaluations).stop_ns
    @test cost.maintenance_ns+cost.evaluation_ns<=last(meter.maintenance).stop_ns
    @test record==G.guard_generation_record(merge(fit,(meter=nothing,)))
end

@testset "跨用途偏好按不同来源计数，同一候选集合双序复算" begin
    T=TddESCat
    default=[("a",),("b",),("c",),("d",)]
    hint(op,scope,status="supported")=(;operators=[op],scope,status)
    sources=[hint("a","x"),hint("a","x"),hint("b","x"),hint("b","y"),
        hint("d","x"),hint("d","z"),hint("d","x","refuted"),hint("c","current")]
    @test T.guard_binding_support(default,sources,"current")==[1,2,0,0]
    order=T.guard_binding_order(default,sources,"current")
    @test order==[2,1,3,4]
    block=(;order,default,attempted=[2,3,4,5],start=2)
    entry(key,outcome,first) = Dict("first"=>first,"program"=>key,"outcome"=>outcome,
        "kind"=>outcome=="reused" ? "equivalent_source" : "first_generation")
    rows=[entry("prior","supported",1),entry("p","supported",2),entry("q","unknown",3),
        entry("prior","reused",1),entry("p","reused",2)]
    report=T.guard_search_comparison(block,rows)
    @test report.delta==1 && report.evaluated==2 && report.applied.index==2
    @test report.original.program==report.applied.program=="p"
    @test report.original.evaluations==2 && report.applied.evaluations==1
    rows[2]["outcome"]="counterexample"
    @test isnothing(T.guard_search_comparison(block,rows).delta)
    rows[3]["outcome"]="supported"
    @test T.guard_search_comparison(block,rows).delta == -1
    rows[2]["outcome"]="evaluation_error"
    @test isnothing(T.guard_search_comparison(block,rows))
    @test isnothing(T.guard_search_comparison(merge(block,(attempted=[2],)),rows))
end

@testset "由不同整数前缀归纳极小参数条件并按三个顺序复算" begin
    G=TddESCat
    digits_of(n)=string.(collect(string(n)))
    example(n)=(;method="digits",port=1,operators=digits_of(n),sequence=n,query=n,
        event=string(n),before=string(-n),scope=string(n),reads=[string(n+1000)],
        status=n÷10==21 ? "supported" : "refuted")
    sources=example.([110,211,212,220])
    domain=Tuple.(digits_of.([111,201,211,219]))
    history=(;records=sources,sequence=300,cutoff="300")
    fit=G.guard_generation([(;active=[Dict("id"=>"digits")])],"thirds",1;history)
    ordered=G.order_guard_bindings!(fit,"digits",Set(domain),())
    block=only(fit.schedules)
    @test block.exact_order==[3,1,2,4] && ordered==domain[[3,4,1,2]]
    @test block.distinction.matches==[4] && block.distinction.arguments==["2","1"]
    @test block.distinction.witnesses==[2,3]
    @test block.distinction.cover.deletion==[(;column=1,source=1),(;column=2,source=4)]
    for digits in ordered
        n=parse(Int,join(digits))
        trace=G.construction_method_call("digits",collect(digits))
        p=G.propose_guard!(fit,string(n),4,"first_generation";trace)
        p["outcome"]=n÷10==21 && n%3==0 ? "supported" : "counterexample"
        push!(block.attempted,p["order"])
    end
    record=G.guard_generation_record(fit)
    @test record["search"]["version"]==3 && !isempty(G.semantic_hash(record))
    report=only(record["search"]["schedules"]).comparison
    @test (report.original.evaluations,report.exact.evaluations,report.applied.evaluations)==(4,4,2)
    @test report.transfer_delta==2
    @test G.guard_ordering_reads(record,2)==sort!([s for r in sources for s in (r.before,r.event,only(r.reads))])
    @test isempty(G.guard_ordering_reads(record,5))
    condition(rows,inputs=String[])=G.guard_binding_distinction(domain,rows,"thirds",300,Set(inputs))
    @test isnothing(condition(sources,["1212"]))
    @test isnothing(condition([sources[1:2]...,merge(sources[3],(reads=["211"],)),sources[4]]))
    contrary=merge(example(219),(status="refuted",))
    rows=[sources;contrary]
    seen=G.guard_binding_distinction(domain,sources,"thirds",300,Set{String}();observed=[sources;example(219)])
    @test seen.previous==[3,4] && isempty(seen.matches)
    blocked=condition(rows,["219"])
    @test blocked.veto==[5] && isempty(blocked.matches)
    reopened=condition(rows)
    @test reopened.cover.unresolved==[5] && isempty(reopened.matches)
end
