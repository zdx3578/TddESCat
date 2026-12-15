using TddESCat, Test

@testset "共同截面、不可逆映射与最小代价" begin
    T=TddESCat
    link(i,j,allowed)=(;ports=(i,j),allowed)
    arrows=[link(1,3,[(1,0)]),link(2,3,[(2,1)])]
    conflict=T.discover_section([[1],[2],[0,1]],arrows)
    @test conflict.status==:fixed_conflict
    @test length(only(conflict.rounds).core)==length(only(conflict.rounds).deletion)==2
    @test T.discover_section([[1],[2],[0,1]],arrows;max_work=2).status==:work_limit
    @test T.discover_section([[1],[2],[0,1]],[merge(first(arrows),(;complete=false))]).status==:incomplete
    neq=[(0,1),(1,0)]
    cycle=[link(1,2,neq),link(2,3,neq),link(3,1,neq)]
    @test T.discover_section(fill([0,1],3),cycle).status==:fixed_conflict
    @test T.discover_section([[0,1]],[link(1,1,neq)]).status==:fixed_conflict
    @test T.discover_section([[0,1],[0,1]],[link(1,2,neq)]).assignment==[0,1]
    reads=[(;values=[0,1,2,3],cost=4),(;values=[0,0,1,1],cost=1),(;values=[0,1,0,1],cost=1)]
    s=T.discover_section([[k] for k in 1:4],();summaries=zeros(Int,4),reads)
    @test s.selected==[2,3] && s.assignment==1:4
    @test all(r->isdisjoint(r.selected,r.cut),s.rounds)
    @test T.discover_section([[0],[1]],();public_keys=[0,0],reads=[(;values=[1,2],cost=0)]).status==:fixed_conflict
    @test T.discover_section([[0],[1]],();summaries=[0,0],reads=[(;values=[0,nothing],cost=1)]).status==:insufficient_reads
    @test T.discover_section([[0],[1]],();summaries=[0,0],reads=[(;values=[0,1],cost=1,updatable=false)]).status==:insufficient_reads
    joint=T.joint_probe([(1,2,4),(2,1,4)],(1,1,4))
    @test joint.status==:excluded && joint.ports==[1,2] && joint.requested==(1,1)
    @test T.joint_probe([(1,2)],(1,2)).status==:solved
    @test T.joint_probe([(1,2)],(1,1);complete=false).status==:incomplete
end

@testset "双侧单孔上下文与模五反例" begin
    T=TddESCat
    contexts=[(;side,v,image=[mod(i+v,5)+1 for i in 0:4]) for side in (:left,:right) for v in 0:4]
    closed=T.contextual_closure([[true,false,false,false,false]],contexts)
    @test closed.status==:closed && allunique(closed.classes)
    @test any(s->s.left==2 && s.right==3 && length(s.path)==1 || s.left==3 && s.right==2 && length(s.path)==1,closed.splits)
    tests=[[1,1,1,2]]
    context=[(;side=:left,image=[2,3,4,4]),(;side=:right,image=[1,1,1,1])]
    c=T.contextual_closure(tests,context)
    @test any(s->s.path==[1,1] && s.answers==(1,2),c.splits)
    @test T.contextual_closure(tests,context;max_work=1).status==:work_limit
    @test T.contextual_closure(tests,[(;image=[nothing,2,3,4])]).status==:incomplete
end
