module ExperimentDefinitionTests
using TddESCat, Test
const T=TddESCat
const X=T.ExperimentSearch
const N=T.NativeActionCategory
const D=T.GeneratedReads
const G=T.GeneratedRoutes
const a=(1,-1,-1)
const b=(2,-1,-1)

function given(columns,answers,current;arm=a,product=false,challenge=false)
    d=D.begin!(D.History(),"r0",fill(UInt8(8),1,length(columns)+1))
    function observe(frame,c)
        id="r"*string(length(d.samples)+1)
        D.advance!(d,T.AdjacentEffects.action_frame_diff(id,d.before,c,d.frame,[frame]))
    end
    for i in eachindex(answers)
        frame=permutedims(UInt8[[col[i] for col in columns];0])
        observe(frame,b)
        frame=copy(frame)
        frame[end]=answers[i]
        observe(frame,arm)
    end
    observe(permutedims(UInt8[current;0]),b)
    q=(;indices=collect(2:2:2length(answers)),answers)
    ports=collect(eachindex(columns))
    cache=Dict{Vector{Int},NamedTuple}()
    result=X.discover_definitions(d,arm,ports,[q],cache)
    if challenge
        roots=Dict(s.event=>s.event for s in d.samples)
        p=(;prior=0,reference=1,latest=3,index=1,final=[0],sources=["r2","r4"])
        app=(;values=[3,4],use=nothing,revisit="r4")
        function run(scenario=p,a=app,groups=roots,budget=65536)
            X.competing_images!((;d,groups),ports,q,scenario,a,result,Ref(budget))
        end
        return run
    end
    product || return only(result.definitions)
    request=merge(q,(;cold=(;status="no_match",)))
    only(X.product_definitions!(result,[request],[(;witness=nothing,operands=nothing)]))
end

function replay()
    @testset "包含闭包必须保留颜色、轮廓和完整命令" begin
        frame=UInt8[2 2 2 0 7;2 1 2 0 7;2 2 2 0 7]
        a=X.command_roles(frame,(6,0,1))
        b=X.command_roles(frame,(6,1,1))
        @test first(a)!=first(b) && last(a)==last(b)
        alt=copy(frame)
        alt[2,2]=4
        @test first(a)==first(X.command_roles(alt,(6,0,1)))
        @test last(b)!=last(X.command_roles(alt,(6,1,1)))
        @test isnothing(X.command_roles(frame,(6,1,4)))
        d=(;frame,samples=[(;frame,command=(6,0,1)),(;frame,command=(6,4,1))])
        q=(;indices=[1,2],answers=[0,8])
        p=(;origins=["a","b"])
        state=X.transport_state()
        test(c,z)=X.transport_proof!(state.frames,z,d,c,q,p)
        @test test((6,1,1),Ref(1)).path=="incomplete" && isempty(state.frames)
        model=test((6,1,1),state.remaining)
        owner,chain=model.alternatives
        @test owner.proof.status=="outside" && chain.proof.value==0
        @test chain.proof.support==[1] && isempty(chain.proof.eligible)
        @test model.deletions==[(;origin="a",values=Int[]),(;origin="b",values=[0])]
        # Both alternative tables must be re-solved after a withdrawal.
        probes=[(;columns=[[1,1,2]],answers=[0,8,1],query=[1]),
                (;columns=[[1,2,2]],answers=[0,8,1],query=[2])]
        @test [r.values for r in X.transport_deletions(probes,["a","b","c"])]==[[8],[0,1],[8]]
    end
    @testset "不列举全部实现也能核对极小定义的共同适用域" begin
        edges=[BitSet([1,2]),BitSet([2,3]),BitSet([1,2,4]),BitSet([3,2])]
        @test X.minimal_edge_union(edges)==BitSet([1,2,3])
        @test isempty(X.minimal_edge_union(BitSet[]))
        @test_throws ErrorException X.minimal_edge_union([BitSet()])
        @test X.guard_status((;inputs=[3],target=[1]),[1,2],(;columns=[[0],[2]],current=[0,2]),[3])=="missing"
    end
    @testset "收窄命令重建后，常值与像外复制仅用于区分" begin
        d=D.begin!(D.History(),"r0",UInt8[8 11 0])
        click=(6,0,0)
        for (c,img) in ((click,UInt8[8 11 11]),(b,UInt8[8 9 0]),((6,1,0),UInt8[8 9 0]))
            id="r"*string(length(d.samples)+1)
            D.advance!(d,T.AdjacentEffects.action_frame_diff(id,d.before,c,d.frame,[img]))
        end
        p=(;sites=[3],prior=0,index=1,origins=["r1",nothing])
        ports=[0,2,3]
        q=(;indices=[1,3],answers=[11,0])
        groups=Dict("r1"=>"r1","r2"=>"r2")
        basis=X.scope_basis(d,groups)
        run(mode="full",budget=65536)=X.scoped_trial!(basis,(;d),click,ports,q,p,
            (;definitions=[(;exact=[1])]),nothing,mode,Ref(budget))
        t=run()
        @test t.status=="outside" && !t.control
        @test t.values==[9,11] && t.copies==[(2,9)] && t.constant==11
        @test run("no_opportunity").status=="changed"
        @test run("full",0).status=="incomplete"
        r=X.observe_scope(t,[9],"separate","full")
        @test r.verdict=="distinguished" && !r.credit
        @test X.observe_scope(t,[2],"separate","full").verdict=="neither"
        @test X.observe_scope(t,[9,2],"separate","full").verdict=="mixed"
        @test X.observe_scope(t,[9],"overlap","full").verdict=="unknown"
        @test X.observe_scope(t,[9],"separate","shadow").verdict=="unknown"
    end
    @testset "固定原查询同时撤销同源许可，恢复所有可竞争解释" begin
        run=given([[1,2],[2,1]],[4,3],[1,1];challenge=true)
        trial=run()
        @test trial.origins && !trial.control && trial.raw=="incomparable"
        @test trial.addition==[3] && trial.pairs==1
        @test trial.tests[2].kind=="before"
        @test trial.cases[trial.tests[2].case].values==[4]
        @test first(trial.cases).values==[3,4]
        @test [u.program.input for u in trial.programs]==[[2],[1]]
        @test [u.support for u in trial.programs]==[[2],[1]]
        @test all(x->x.program.body.restricted,trial.programs)
        measure(values,separation="separate",mode="full")=
            X.measure_challenge((;challenge=trial),values,separation,mode)
        @test measure([4]).survivor==2 && measure([4]).broken==1
        @test measure([2]).verdict=="neither" && measure([4,3]).verdict=="mixed"
        @test measure([3],"overlap").verdict=="unknown"
        @test isnothing(measure([4],"separate","shadow").survivor)
        @test isnothing(measure(Int[],nothing).broken)
        p=(;prior=0,reference=1,latest=3,index=1,final=[0],sources=["r2","r4"])
        app=(;values=[3,4],use=nothing,revisit="r4")
        @test run(p,app,Dict(),0).status=="incomplete"
        @test isnothing(run(merge(p,(;final=nothing))))
        @test isnothing(run(merge(p,(;final=[4]))))
        borrow=Dict("r$i"=>"r$i" for i in 1:5)
        borrow["r4"]="r2"
        registered=run(p,app,borrow)
        joint=only(t for t in registered.tests if t.kind=="joint")
        @test registered.cases[joint.case].rows==[1,2]
        @test isempty(registered.cases[joint.case].values)
        @test !run(p,app,Dict()).origins
        @test isempty(run(p,merge(app,(;revisit=nothing))).addition)
        # A hidden predecessor cannot silently become a bottom marker.
        data=[(;column=[-1,-1,2,3],current=2,sites=[-2])]
        query(denied)=X.local_images(data,[2,3,2,4],[3],BitSet(denied),BitSet())
        @test query(Int[]).values==[2]
        @test isempty(query([2]).values) && query([2]).rejected==[(3,4)]
        @test query([2,4]).values==[2] && isempty(only(query([2,4]).routes).inputs)
    end
    @testset "同令像上联合分解与反例" begin
        old=[2,3,3,4]
        cols=[[0,0,1,1],[0,1,0,1],[0,0,1,1]]
        query=[0,1,0]
        p=given(cols,old,query;product=true)
        @test p.status=="defined" && only(p.stages).complete
        s=only(p.alternatives)
        @test s.row==2 && sort(s.inputs)==[1,2]
        @test all(!isnothing,s.proof.deletions) && s.proof.eligible==[2] && s.proof.value==3
        @test isnothing(given([[10,0,10]],[0,8,0],[0];product=true))
        fields=[(;column=v,current=query[i],sites=[i]) for (i,v) in pairs(cols)]
        shape=X.derive_order(N.CHANNEL[],5)
        solve(rows;kwargs...)=X.product_plan(fields,shape,old,rows;kwargs...)
        @test solve(Int[]).status=="missing"
        @test solve([1]).status=="conflict"
        @test solve([1,2];budget=1).status=="incomplete"
        @test solve([2];budget=solve([2]).spent).status=="defined"
        @test solve([2];budget=solve([2]).spent-1).status=="incomplete"
        mixed=X.product_plan([(;column=[0,1],current=k,sites=[k+1]) for k in 0:1],
                             X.derive_order(N.CHANNEL[],3),[2,3],[1,2])
        @test mixed.status=="split" && length(mixed.solutions)==2
        # A working joint choice for the first row alone cannot become a
        # unique answer if testing the other row runs out of resources.
        partial=X.product_plan([(;column=[0,1],current=k,sites=[k+1]) for k in 0:1],
                               X.derive_order(N.CHANNEL[],3),[2,3],[1,2];budget=3)
        @test partial.status=="incomplete" && !last(partial.stages).complete
        @test !isempty(partial.solutions)
    end
    @testset "从真实有序关系求投影、删除与回代" begin
        old=[5,5,11,11,5,11,5,11,5,11,5,11]
        r=given([fill(2,length(old))],old,[4])
        @test r.trigger.reason=="conflict" && r.conflict==(1,3)
        @test r.ordered.steps==["order","pullback","image","difference","inverse"]
        @test r.ordered.first_local==3 && r.ordered.history[2].conflict==(4,7)
        answer=last(r.ordered.trace).proof
        @test answer.support==[7,9,11] && answer.value==5
        @test all(!isnothing,answer.deletions)
        @test last(answer.deletions)==(4,7)
        @test T.finite_table(answer.body.domain,answer.body.values)([11,5,11])==5
        @test isnothing(T.finite_table(answer.body.domain,answer.body.values)([3,3,3]))
        @test isnothing(X.incidence([(1,3),(2,3)],3))
        @test isnothing(X.incidence([(2,1)],2))
        @test T.finite_obstacle(:unexpressed).wake=="new_expression"
        @test T.finite_obstacle(:outside).reason=="outside"
        @test T.finite_obstacle(:pending).reason=="incomplete"
        @test_throws ArgumentError T.finite_obstacle(:unexpected)
    end
    @testset "消去重复列，保留别名和域外缺答" begin
        p=given([[10,0,10],[10,0,10],[0,0,0]],[0,8,0],[0,0,1])
        @test only(p.inputs).sites==[1,2] && p.rejected.count==1
        @test p.rejected.witness==(3,1,2)
        f=only(p.inputs).proof
        @test f.status=="defined" && f.support==f.eligible==[2] && f.value==8
        @test f.body.domain==[[10],[0]] && f.body.values==[0,8]
        alt=given([[10,0,10]],[0,8,0],[1])
        @test only(alt.inputs).proof.status=="outside" && isnothing(only(alt.inputs).proof.value)
        # A bijection on labels cannot create a new conflict.
        other=given([[2,5,2]],[5,4,5],[5])
        @test only(other.inputs).proof.value==4 && only(other.inputs).proof.support==[2]
        @test other.ordered.history==p.ordered.history
    end
end
replay()
N.with_backend(N.contract()) do
    N.begin_dispatch!()
    replay()
end
end
