module OrderedRevisionTests
using Test, TddESCat
const T=TddESCat
const N=T.NativeActionCategory

function example(label,purpose,at)
    rows=[[0,3,2],[0,4,2]]
    old=T.Slot(0)
    (;scope=label,purpose,at,events=[label*"1",label*"2"],test=label*"3",issued=at+1,settled=at+2,
        old,new=T.revision_term(old,[1]),rows,target=[1,0],query=rows[1],actual=1,ports=[1],
        phase=:before,effect=:pure,failure=nothing,learn_bindings=true)
end

@testset "异用途重证后生成新序条件，撤证后旧授权不复活" begin
    N.with_backend(N.contract()) do
        k=T.OnlineKnowledge()
        base=T.publish_revision!(k,example("e",:first,1),example("f",:first,5))
        @test base.status===:published
        a=example("x",:first,9)
        b=example("y",:second,19)
        rows=[[80,1,0,0,8,4],[80,3,6,1,7,3],[80,3,4,1,7,3]]
        d=(;purpose=:third,generation=1,parent=base.id,definition=base.definition,at=17,roots=["prior","counter"],
            question=T.port_problem(rows,[0,6,0],[1]),domain=(("x",1,2),80,1),
            event="counter",guard=3,value=1,operands=[[80,3,x,1,7,3] for x in (6,7,6)],
            supported=[6,7,6],failed=4,actual=0,original_port=2,supplied=[1,2])
        input=T.ordered_revision_constraints(d)
        @test !hasproperty(input,:supplied) && !hasproperty(input,:original_port)
        program=T.derive_order(a,b,input)
        @test program.port==2 && program.up && program.boundary==6
        method=T.order_generator(a,b)
        @test T.apply_order_generator(method,input)==program
        other=[[80,1,0,0,8,4],[80,3,1,1,9,3],[80,3,1,1,6,3]]
        changed=merge(input,(;purpose=:fourth,question=T.port_problem(other,[0,9,0],[1]),
            failed=6,operands=[[80,3,1,1,x,3] for x in (9,10,9)],supported=[9,10,9]))
        rebound=T.apply_order_generator(method,changed)
        @test rebound.body==method && rebound.port==4 && rebound.boundary==9 && rebound.up
        for bad in ((;operation=:invented),(;source=:later),(;condition=:permit))
            @test isnothing(T.apply_order_generator(merge(method,bad),changed))
        end
        @test T.ordered_revision_value(program,[80,3,8,1,7,3])==8
        @test isnothing(T.ordered_revision_value(program,[80,3,4,1,7,3]))
        @test isnothing(T.ordered_revision_value(program,[80,3,8,0,7,3]))
        @test isnothing(T.derive_order(a,merge(b,(;purpose=:first)),input))
        @test isnothing(T.derive_order(a,merge(b,(;purpose=:third)),input))
        @test isnothing(T.derive_order(a,b,merge(input,(;roots=[a.test]))))
        @test isnothing(T.derive_order(a,b,merge(input,(;actual=4))))
        state=T.order_store()
        job=T.register_order_request!(k.dependencies,state,d)
        append!(state.witnesses,[a,b])
        @test isempty(T.activate_orders!(k.dependencies,state,19))
        current=only(T.activate_orders!(k.dependencies,state,21))
        @test current.program==program && current.request==job
        @test isempty(T.activate_orders!(k.dependencies,state,21))
        chosen=(;id=current.id,request=job,member=1,expected=8)
        plan(c)=(;visible=(;choices=NamedTuple[]),ordered=(;probes=[c],choices=NamedTuple[]))
        @test T.check_order_permission(k.dependencies,plan(chosen))
        @test_throws ErrorException T.check_order_permission(k.dependencies,plan(merge(chosen,(;member=2))))
        @test_throws ErrorException T.check_order_permission(k.dependencies,plan(merge(chosen,(;expected=4))))
        result=T.order_receipt()
        T.order_paid!(k.dependencies,state,result,chosen,8,"s","bill","group",23)
        id=only(result.authorized).id
        @test state.active[job].paid && state.active[job].id==id
        @test T.verify_orders(k,state,23)
        orphan=deepcopy(k)
        delete!(orphan.constructions.method_tasks,d.parent)
        @test_throws ErrorException T.verify_orders(orphan,state,23)
        branch=deepcopy(state)
        empty!(branch.active)
        @test_throws ErrorException T.verify_orders(k,branch,23)
        empty!(branch.requests)
        @test_throws ErrorException T.verify_orders(k,branch,23)
        more,branch=deepcopy(k),deepcopy(state)
        second=T.register_order_request!(more.dependencies,branch,merge(d,(;roots=["alt"],event="alt")))
        other=only(T.activate_orders!(more.dependencies,branch,21))
        @test other.generator!=current.generator && second!=job
        T.invalidate_dependents!(more.dependencies,["counter"])
        @test current.generator in more.dependencies.invalid && other.generator ∉ more.dependencies.invalid
        @test isempty(T.activate_orders!(more.dependencies,branch,24))
        @test T.verify_orders(more,branch,24)
        other,branch=deepcopy(k),deepcopy(state)
        T.invalidate_dependents!(other.dependencies,["bill"])
        @test id in other.dependencies.invalid && current.id ∉ other.dependencies.invalid
        @test isempty(T.activate_orders!(other.dependencies,branch,25))
        @test !branch.active[job].paid && branch.active[job].id==current.id
        renewed=T.order_receipt()
        T.order_paid!(other.dependencies,branch,renewed,chosen,8,"s2","independent","g2",27)
        @test only(renewed.authorized).id!=id && id in other.dependencies.invalid
        @test T.verify_orders(other,branch,27)
        copy=deepcopy(state)
        empty!(copy.witnesses)
        @test_throws ErrorException T.verify_orders(k,copy,23)
        T.invalidate_dependents!(k.dependencies,[b.test])
        @test id in k.dependencies.invalid && current.generator in k.dependencies.invalid
        @test base.id ∉ k.dependencies.invalid && job ∉ k.dependencies.invalid
        @test isempty(T.activate_orders!(k.dependencies,state,25))
        push!(state.witnesses,example("w",:other,26))
        revised=only(T.activate_orders!(k.dependencies,state,29))
        @test revised.id!=current.id && !state.active[job].paid && revised.program==program
        @test T.verify_orders(k,state,29)
        fail=T.order_receipt()
        T.order_paid!(k.dependencies,state,fail,merge(chosen,(;id=revised.id)),1,"n","e","m",31)
        @test only(fail.withdrawn)==revised.id && job ∉ keys(state.active)
        @test isempty(T.activate_orders!(k.dependencies,state,35))
    end
end
end
