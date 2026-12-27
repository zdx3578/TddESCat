module EffectGeneralizationTests
using TddESCat, Test, Random
const T=TddESCat
const N=T.NativeActionCategory
n(i)=T.Literal("Integer",i)
op(s,a,b)=T.Call(s,a,b)
const registry=T.evidence_signature()
registry["plus"]=T.primitive(["Integer","Integer"],"Integer")
registry["minus"]=T.primitive(["Integer","Integer"],"Integer")
registry["tuple"]=T.primitive(["Atom","Atom"],"Atom")
registry["key"]=T.primitive(String[],"Atom")
function sample(rng,d)
    if d==0 || rand(rng)<0.25
        return rand(rng,Bool) ? T.Slot(rand(rng,0:2)) : n(rand(rng,-2:3))
    end
    op(rand(rng,["plus","minus"]),sample(rng,d-1),sample(rng,d-1))
end
function trial(pair)
    a,b=pair
    s=fill("Integer",3)
    r=T.anti_unify(a,b,registry;left_slots=s,right_slots=s)
    @test T.term_shape(T.instantiate_term(r.pattern,r.left_args))==T.term_shape(a)
    @test T.term_shape(T.instantiate_term(r.pattern,r.right_args))==T.term_shape(b)
    (T.term_shape(r.pattern),r.sorts,T.term_shape.(r.left_args),T.term_shape.(r.right_args),r.result_sort)
end
@testset "反统一的原结构、重绑定和类型化参数" begin
    rng=MersenneTwister(65)
    inputs=[(sample(rng,4),sample(rng,4)) for _ in 1:135]
    reference=trial.(inputs)
    N.with_backend(N.contract()) do
        @test trial.(inputs)==reference
        r=T.anti_unify(op("vec",n(2),n(2)),op("vec",n(4),n(4)),registry)
        @test T.render_term(r.pattern)=="(vec ?#0 ?#0)"
        w=N.CHANNEL[]
        queries=length(w.generalizations)
        r=T.anti_unify(op("vec",n(-50),n(-50)),op("vec",n(12),n(12)),registry)
        @test length(w.generalizations)==queries
        @test T.render_term(only(r.left_args))=="i-50"
        @test T.render_term(only(r.right_args))=="i12"
        @test T.render_term(T.anti_unify(op("vec",n(2),n(2)),op("vec",n(4),n(7)),registry).pattern)=="(vec ?#0 ?#1)"
        @test isnothing(T.anti_unify(T.Slot(0),T.Slot(0),registry;left_slots=["RoleBefore"],right_slots=["RoleAfter"]))
        @test_throws ArgumentError T.anti_unify(T.Slot(3),n(3),registry)
        lit=T.Literal("Atom","key")
        call=T.Call("key")
        other=T.Literal("Atom","another")
        @test T.render_term(lit)==T.render_term(call)
        solution=trial((op("tuple",lit,call),op("tuple",other,other)))
        @test solution[2]==["Atom","Atom"]
        @test trial((T.Slot(0),T.Slot(0)))[2]==["Integer"]
    end
end
end
