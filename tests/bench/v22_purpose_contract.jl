module GeneratedPurposeCandidateTests
using TddESCat, Test
const T=TddESCat
const G=T.GeneratedRoutes
const N=T.NativeActionCategory
const frame=UInt8[1 1 3;4 4 5]
const arm=(1,-1,-1)
const caller=(2,-1,-1)
const second=(6,2,1)
const menu=[arm,caller,second]
const a=[(0,0),(1,0)]
const b=[(0,1),(1,1)]
const reads=["anchor","u","v","w","y","z","now"]
const groups=Dict("u"=>"u","v"=>"v","w"=>"w","y"=>"y","z"=>"z")

function effect(id,prior,value,source,sites;rival=nothing,guards=G.Clause[])
    alternatives=NamedTuple[(;value,sources=[source])]
    isnothing(rival) || push!(alternatives,(;value=rival,sources=["w"]))
    rivals=Int[r.value for r in alternatives if r.value!=value]
    (;id,members=sites,phase=0,prior,value,guards,rivals,evidence=alternatives,
      sources=sort!(unique([ref for row in alternatives for ref in row.sources])))
end
row(c,events...)=(;command=c,before="now",effects=NamedTuple[events...],reads)
observation()=T.PublicObservation("opaque","arbitrary",[frame],"NOT_FINISHED",0,1,
    Dict("id"=>2),[1,2,6],false)

function compare(;progress=false,experiment=false,guards=G.Clause[],confirmations=groups,
        history=G.Memory(),carry=false,unknown=false,remaining=4,invalid=Set{String}())
    restore=effect("reopen",1,2,"u",a)
    closing=effect("restore",2,1,"v",a;guards=[[(x,y,2) for (x,y) in a];carry ? [(1,1,4)] : G.Clause[]])
    next=effect("new",4,7,"y",b)
    needs=[(x,y,7) for (x,y) in b]
    unknown && push!(needs,(2,1,5))
    gain=effect("unmet",7,9,"z",b;guards=needs)
    alternative=effect("test",4,8,"y",b;rival=9)
    fixed=effect("hold",4,4,"u",[(1,1)])
    forecasts=NamedTuple[carry ? row(arm,restore,fixed) : row(arm,restore)]
    demands=NamedTuple[row(caller,closing)]
    if progress
        push!(forecasts,row(second,next))
        demands[1]=row(caller,closing,gain)
    end
    if experiment
        push!(forecasts,row(caller,alternative))
        history.paid["experiment"]=1
    end
    ctx=G.purpose_context(confirmations,guards)
    observations=[(;event=ref,command=cmd) for (ref,cmd) in
        [("u",arm),("v",caller),("y",experiment ? caller : second),("z",caller),("w",caller)]]
    build(;kw...)=G.prepare(history,observation(),"now",menu,forecasts,demands,remaining;invalid,observations,kw...)
    initial=build()
    candidate=build(;purpose=ctx)
    @test build()==initial
    @test !hasproperty(initial,:purpose)
    initial,candidate
end

function run()
    N.begin_dispatch!()
    @testset "终值已满足时，撤掉仅能恢复原状的准备投票" begin
        old,new=compare()
        @test old.offer.kind=="prepare" && old.offer.command==arm
        @test isempty(new.offers) && isnothing(new.offer)
        @test new.purpose.reason=="restore" && new.purpose.present==2 && new.purpose.missing==0
        @test new.purpose.selection=="abstain"
        @test new.purpose.removed==old.offer.scope
        @test new.purpose.control===false
        @test_throws ErrorException G.freeze(new,(;))
        _,fresh=compare(;progress=true)
        @test fresh.offer.command==second && fresh.offer.effect.value==9
        @test fresh.purpose.selection=="advance" && fresh.purpose.independent==["y","z"]
        @test fresh.offer.scope!=old.offer.scope
        @test fresh.purpose.missing==0 && fresh.purpose.admitted==2
        @test isnothing(last(compare(;progress=true,unknown=true)).offer)
        @test isnothing(last(compare(;progress=true,confirmations=merge(groups,Dict("z"=>"y")))).offer)
        @test isnothing(last(compare(;progress=true,invalid=Set(["z"]))).offer)
        @test isnothing(last(compare(;remaining=1)).offer)
    end
    @testset "保护、反例和确认组约束不能被换题绕过" begin
        _,changed=compare(;experiment=true)
        @test changed.offer.kind=="experiment" && changed.offer.command==caller
        @test changed.purpose.selection=="experiment" && isnothing(changed.offer.plan)
        @test changed.purpose.independent==["y","w"]
        @test changed.purpose.admitted==0
        @test isnothing(last(compare(;experiment=true,carry=true)).offer)
        @test isnothing(last(compare(;progress=true,carry=true)).offer)
        @test isnothing(last(compare(;experiment=true,confirmations=merge(groups,Dict("w"=>"y")))).offer)
        @test isnothing(last(compare(;experiment=true,guards=[(1,1,4)])).offer)
        @test isnothing(last(compare(;progress=true,guards=[(1,1,4)])).offer)
        @test_throws ErrorException compare(;guards=[(1,1,7)])
        @test_throws ErrorException compare(;guards=[(1,1,4),(1,1,4)])
        @test G.purpose_groups([["u","v"],["u"]],groups)==["v","u"]
        @test isnothing(G.purpose_groups([["u","v"],["u"],["v"]],groups))
        @test isnothing(G.purpose_groups([["u"],["absent"]],groups))
        @test isnothing(G.purpose_groups([["u"],["unpaid"]],merge(groups,Dict("unpaid"=>nothing))))
    end
end

run()
N.with_backend(N.contract()) do
    run()
end
end
