module ConstructReplay
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory

function witness(left,right;source="left")
    signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"construct-typed",
        "sorts"=>[Dict{String,Any}("id"=>"Integer")],"operators"=>Dict{String,Any}[])
    cols=fill(("Integer","before"),3)
    a,b=[T.relation_atom!(signature,name,cols) for name in ("left","right")]
    term=T.relation_join!(signature,a,b;shared=[(1,0)],output=[0,4]).term
    scope=T.RelationScope("game","before","owner","graph","before")
    e=T.RelationEvaluation(scope,Dict("left"=>1,"right"=>2,"before"=>3,"other"=>4),5)
    T.observe_relation!(e,"left",cols,left;event_reads=[source],domain_complete=true)
    T.observe_relation!(e,"right",cols,right;event_reads=["right"],domain_complete=true)
    run=T.relation_execution(term,e,signature;slots=["SceneBefore"])
    result=T.advance_relation_execution!(run,e,1)
    while result.status==:incomplete
        result=T.advance_relation_execution!(run,e,1)
    end
    row=only(values(result.table.rows))
    return (row,sort(e.witnesses[row]["parents"]))
end

N.with_backend(N.contract()) do
    @testset "43 同义替代、纯环及撤证后的实际输出" begin
        catalog=T.ComputeCapabilities()
        add(name,out,input,meaning=T.LITERAL_MEANING)=
            T.register_capability!(catalog,name,out,(input,),identity,isequal;meaning)
        solve()=T.resolve_capability(catalog,:answer,(:raw,);requirements=(:answer=>T.LITERAL_MEANING,))
        add(:cycle,:answer,:intermediate)
        add(:back,:intermediate,:answer)
        add(:wrong,:answer,:raw,T.SCHEDULE_MEANING)
        @test !solve().ready
        add(:a,:answer,:raw)
        add(:b,:answer,:raw)
        initial=solve()
        @test only(initial.steps).name==:a
        first=T.execute_capability(initial,(;raw=19))
        @test first==19
        T.withdraw_capability!(catalog,:a,1)
        @test_throws ErrorException T.execute_capability(initial,(;raw=19))
        repair=solve()
        @test only(repair.steps).name==:b
        @test T.execute_capability(repair,(;raw=19))==first
        T.withdraw_capability!(catalog,:b,1)
        @test !solve().ready
    end
    @testset "44 撤行、保序与同值异源" begin
        left=[(1,7,10),(1,7,11)]
        right=[(7,4,13),(7,4,14),(7,4,15)]
        six=witness(left,right)
        @test length(last(six))==6
        @test witness(reverse(left),reverse(right))==six
        three=witness(left[1:1],right)
        @test length(last(three))==3 && issubset(last(three),last(six))
        @test first(witness(left,right;source="other"))!=first(six)
        @test witness(left,right)==six
    end
    @testset "45 未知隔离、补读与精确秩" begin
        cells=Dict((1,1)=>T.proven,(2,1)=>T.proven,(3,1)=>T.disproven)
        solve(seed)=only(T.relational_factors(1:3,1:1,cells,[seed]).concepts)
        known=solve([1])
        @test known.extent==[1,2] && solve(known.extent)==known
        delete!(cells,(2,1))
        @test solve([1])==(;extent=[1],intent=[1],possible=[1,2])
        @test T.rational_cut([1 1;1 nothing]).status==:unknown_legal_cell
        cells[(2,1)]=T.proven
        @test solve([1])==known
        @test T.rational_cut([1 1;2 2]).factor.rank==1
        @test T.rational_cut([1 1;1 0]).factor.rank==2
    end
    @testset "46 三元反例、两份不可比解及原队列续算" begin
        cols=[[1,1,2],[1,2,2]]
        choices=Set.([[1,2],[2,3],[1,3]])
        solve(cols;kw...)=T.witnessed_joint_refinements(cols,choices;bindings=["a","b","c"],kw...)
        full=solve(cols)
        @test full.minimal==[[1],[2]] && full.first.core==[1,2,3]
        @test [r.answers for r in full.first.restored]==[[3],[1],[2]]
        cut=solve(cols;limit=1)
        @test cut.status=="limited"
        @test solve(cols;resume=cut.cursor)==full
        @test_throws ErrorException solve([[1,1,1],cols[2]];resume=cut.cursor)
    end
end
end
