using Test, TddESCat

@testset "父谓词漏放的负例决定多个附加条件" begin
    G=TddESCat
    yes,no,unknown=G.proven,G.disproven,G.unknown_truth
    # Incidence columns in a finite Boolean table. The last row is unlabelled.
    row(cols...)=[Int(j in cols) for j in 0:15]
    counts=[row(2,3,7),row(7),row(2,3),row(2,3,7),nothing]
    a=[yes,yes,yes,no,unknown]
    solve(values=a,features=counts;origin=identity)=G.guard_repair_cover(values,features,[1],[2,3,4],origin)
    proof=solve()
    @test proof.columns==[2,3,7]
    @test proof.negative==[2,3] && proof.omit_parent==4
    @test proof.cover.status=="covered" && proof.cover.selected==[1,3]
    @test proof.cover.deletion==[(column=1,source=2),(column=3,source=3)]
    @test isnothing(solve([no,yes,yes,no]))
    @test isnothing(solve([yes,yes,yes,yes]))
    @test isnothing(solve([yes,yes,yes,unknown]))
    @test isnothing(solve([yes,unknown,yes,no]))
    @test isnothing(solve(a,[row(2,7),nothing,row(2),row(2,7)]))
    @test isnothing(solve(a,[row(2,7),row(7),row(2),row(2)]))
    @test isnothing(solve(a,[row(2,7,8),row(7),row(2),row(2,7,8)])) # one column suffices
    @test isnothing(solve(a,[row(2,7),row(7),row(2,7),row(2,7)])) # indistinguishable
    @test isnothing(solve(;origin=i->min(2,i)))
    @test isnothing(solve(;origin=i->i==3 ? 2 : i))
    @test isnothing(G.guard_repair_cover(a,counts,[1],[2,4]))
    # A three-column solution needs a fourth negative to prove the parent.
    domain=[row(0,8,15),row(0,8),row(0,15),row(8,15),row(15),row(0,8,15)]
    wide=G.guard_repair_cover([yes,yes,yes,yes,no,no],domain,[1],[2,3,4,5,6])
    @test wide.omit_parent==6 && wide.columns==[0,8,15]
    @test getproperty.(wide.cover.deletion,:source)==[4,3,2]
    signature=Dict{String,Any}("sorts"=>Any[],"operators"=>Any[])
    query=G.repair_condition_query!(signature,8,wide.columns[wide.cover.selected])
    @test G.query_columns(signature,query.sort)==[G.BEFORE_ROLE_COLUMN]
    @test query.term.name==first(query.term.children).name
    @test last(query.term.children).name!=query.term.name
    @test G.render_term(query.term)==G.render_term(G.conjoined_relation_condition!(signature,8,[0,8,15]).term)
end

@testset "顶层删臂证据不能代替迁移后的逐列复验" begin
    G=TddESCat
    yes,no,unknown=G.proven,G.disproven,G.unknown_truth
    negatives=[10,20,30]
    primary=[yes,yes,no]
    first_col=[no,yes,yes]
    second_col=[yes,no,yes]
    root=G.guard_transfer_witnesses(primary,[no,no,yes],negatives,identity)
    @test root["version"]==1 && root["omissions"]==[30,10]
    columns=[primary,first_col,second_col]
    transfer=G.guard_condition_transfer(root,columns,negatives,identity)
    @test transfer["version"]==2 && transfer["status"]=="witnessed"
    @test transfer["condition_omissions"]==[30,10,20]
    shared=G.guard_condition_transfer(root,columns,negatives,i->i==20 ? 10 : i)
    @test shared["status"]=="unproven" && isnothing(shared["condition_omissions"])
    for replacement in ([no,no,yes],[unknown,no,yes])
        failed=G.guard_condition_transfer(root,[primary,first_col,replacement],negatives,identity)
        @test failed["status"]=="unproven" && isnothing(failed["condition_omissions"])
        @test failed["omissions"]==[30,10]
        @test !G.guard_transfer_credit(failed,(),[],1)
    end
    missing=G.guard_transfer_witnesses(primary,[no,no,yes],negatives,_ -> 0)
    @test G.guard_condition_transfer(missing,columns,negatives,identity)["status"]=="unproven"
end

@testset "多条件后代保留父调用、来源隔离与撤回" begin
    G=TddESCat
    # A typed integer predicate with two additional predicates. The examples
    # are algebraic terms only and do not construct public trial records.
    port=Dict("inputs"=>["Integer"],"output"=>"Set")
    registry=Dict{String,Any}(k=>port for k in ("even","odd","multiple","positive","bounded"))
    registry["intersect"]=Dict("inputs"=>["Set","Set"],"output"=>"Set","descriptor"=>Dict("kind"=>"Join"))
    x=G.wire_parameter(0)
    parent=Dict{String,Any}("id"=>"filter","header"=>"guard_integer","parameters"=>[port],
        "reads"=>["integers"],"questions"=>["selection"],"body"=>G.wire_call(1,[x]))
    methods=Dict("filter"=>parent)
    right=G.wire_call("intersect",[G.wire_call("positive",[x]),G.wire_call("bounded",[x])])
    function term_source(name)
        trace=G.wire_call("intersect",[G.construction_method_call("filter",[name]),right])
        wire=G.expand_construction_calls(trace,methods,registry,parent["header"])
        dom=name=="even" ? [-2,1,2,4] : [-1,1,2,3]
        p=name=="even" ? iseven : isodd
        truth=map(n->p(n) ? G.proven : G.disproven,dom)
        features=[[Int(n>0),Int(n<3),zeros(Int,14)...] for n in dom]
        keep=findall(n->p(n) && 0<n<3,dom)
        cover=G.guard_repair_cover(truth,features,keep,setdiff(eachindex(dom),keep))
        frozen=G.parse_json(G.JSON.json(cover))
        repair=Dict{String,Any}("scope"=>name,"port"=>1,"repair_cover"=>frozen,
            "omissions"=>dom[[cover.omit_parent,first(cover.negative)]])
        return (;ref=name,question=name,header=parent["header"],wires=[wire],traces=[trace],reads=[name],
            lengths=[ncodeunits(G.canonical_bytes(trace))],params=["Integer"],repair)
    end
    left,other=term_source("even"),term_source("odd")
    learn(r)=G.learn_construction_method(left,1,r,1,registry,methods)
    @test isnothing(learn(merge(other,(reads=left.reads,))))
    child=learn(other).method
    @test G.guard_repair_width(child)==2
    @test child["repair"]["sources"]==[left.repair,other.repair]
    @test Set(child["reads"])==Set(["integers","even","odd"])
    methods[child["id"]]=child
    apply=G.construction_method_call(child["id"],["multiple"])
    @test G.expand_construction_calls(apply,methods,registry,parent["header"])==
        G.wire_call("intersect",[G.wire_call("multiple",[x]),right])
    @test !G.independent_guard_repair([child["id"]],methods,"odd",1)
    @test !G.independent_guard_repair([child["id"]],methods,"other",2)
    @test G.independent_guard_repair([child["id"]],methods,"other",1)
    nested=Dict("id"=>"outer","body"=>G.wire_call("intersect",[apply,right]))
    peers=Dict{String,Any}(methods)
    peers["outer"]=nested
    failures=(records=[(;method=child["id"],status="refuted",sequence=1,query="multiple")],sequence=1,cutoff="ints")
    language=(;methods=collect(values(peers)))
    allowed,_=G.applicable_guard_repairs([(;active=language.methods)],language,"other",1,failures)
    @test only(only(allowed).active)==parent
end
