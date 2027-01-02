using Test, Random
if !isdefined(@__MODULE__, :Effects)
    include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
    const Effects=AdjacentEffects
    include(joinpath(@__DIR__,"../bench/v22_test_kernel.jl"))
end

function alias_case(E,width,repeat_count)
    rows=2*(1<<width)
    # Interleave roots so that sorting the columns independently is wrong.
    axes=[let col=[1+((div(i-1,2)>>(k-1))&1) for i in 1:rows]
        E.QuotientAxis((:public_cell,:at,k+width*j),Any[col...],col)
    end for j in 0:repeat_count-1 for k in 1:width]
    choices=[E.QuotientOption[(i,1,axes[i]) for i in k:width:length(axes)] for k in 1:width]
    proof=(;classes=repeat(1:(rows÷2),inner=2),table=[1+isodd(count_ones(i)) for i in 0:(rows÷2-1)],witness=(0,0))
    answers=[E.Edit[(0,0,1,7)],E.Edit[(0,0,1,8)]]
    args=(answers,BitSet(),["p","q"],fill(1,rows))
    bank=E.QuotientCatalog()
    E.keep_quotient_block!(bank,:port,choices,proof,args...)
    (;bank,choices,proof,args)
end

@testset "先验证每列的实际可读行再组合独立定义" begin
    E=Effects
    (;bank,choices,proof,args)=alias_case(E,4,256)
    @test length(bank)==256^4
    @test length(bank.blocks)==1
    @test sum(length,only(bank.blocks).choices)==1024
    # Four reads are applicable, one per coordinate. No other alias may
    # borrow their observations even though all training partitions match.
    frame=fill(UInt8(99),1,1024)
    selected=[25,1022,7,44]
    frame[selected].=UInt8[1,2,1,1]
    input=E.QuotientInput((1,-1,-1),(2,-1,-1),(0,0),1,1,frame)
    scan=E.QuotientBindingScan(input)
    rule=only(E.bound_quotients(bank,scan))
    @test [a.program[3] for a in rule.axes]==sort(selected)
    @test E.bind_quotient(rule,scan).answer==args[1][2]
    @test E.read_quotient_sources!(String[],bank)==["p","q"]
    frame[selected[1]]=99
    @test isempty(E.bound_quotients(bank,E.QuotientBindingScan(input)))
    @test length(bank)==256^4
end

@testset "按输入求交与逐项回代的次序、未决行、未见命令和并列解释一致" begin
    E=Effects
    rng=MersenneTwister(72901)
    for (width,aliases) in ((1,4),(2,3),(3,4),(4,3))
        family=alias_case(E,width,aliases)
        (;choices,proof,args)=family
        for _ in 1:28
            bank=E.QuotientCatalog()
            answers,unresolved,sources,kinds=deepcopy(args)
            union!(unresolved,rand(rng,1:length(kinds),rand(rng,0:2)))
            kinds.=rand(rng,1:2,length(kinds))
            shuffled=[shuffle(rng,axis) for axis in shuffle(rng,choices)]
            E.keep_quotient_block!(bank,:screen,shuffled,proof,answers,unresolved,sources,kinds)
            frame=rand(rng,UInt8[1,1,2,2,9],1,width*aliases)
            input=E.QuotientInput((rand(rng,1:3),-1,-1),(2,-1,-1),(0,0),1,1,frame)
            reference=Tuple[]
            for recipe in Iterators.product(shuffled...)
                sorted=sort!(collect(recipe);by=first)
                rule=E.QuotientRule(:screen,[q[3] for q in sorted],proof,answers,unresolved,sources,kinds)
                value=E.bind_quotient(rule,input)
                isnothing(value) && continue
                push!(reference,([q[1] for q in sorted],[q[2] for q in sorted],value))
            end
            sort!(reference;by=r->r[1:2])
            scan=E.QuotientBindingScan(input)
            actual=[E.bind_quotient(rule,scan) for rule in E.bound_quotients(bank,scan)]
            @test actual==last.(reference)
        end
    end
end

@testset "空读数、独立许可、顺序和伪造别名" begin
    E=Effects
    book=E.QuotientCatalog()
    proof=(;classes=[1,1],table=[1],witness=(0,0))
    E.keep_quotient_block!(book,:port,E.QuotientChoices(),proof,[E.Edit[]],BitSet(),["r","s"],[1,1])
    input=E.QuotientInput((1,-1,-1),(2,-1,-1),(0,0),1,1,ones(UInt8,1,2))
    rule=only(E.bound_quotients(book,E.QuotientBindingScan(input)))
    @test isempty(rule.axes) && E.bind_quotient(rule,input).support==2
    family=alias_case(E,2,4)
    (;bank,choices)=family
    scan=E.QuotientBindingScan(E.QuotientInput((1,-1,-1),(2,-1,-1),(0,0),1,1,ones(UInt8,1,8)))
    active=E.bound_quotients(bank,scan)
    @test length(active)==16
    scope=(E.quotient_scope(scan.input),:point,-1,-1)
    trials=Dict{Any,Tuple{Int,Int}}()
    @test isempty(E.confirmed_point_rules(bank,scope,trials))
    for id in (2,3,5,7)
        key=(scope,1,E.bind_quotient(active[id],scan).identity)
        trials[key]=id==5 ? (2,1) : (1,0)
    end
    actual=E.confirmed_point_rules(bank,scope,trials)
    @test [r.axes for r in actual]==[active[i].axes for i in (2,3,7)]
    for altered in ([choices[1],choices[1]],[[choices[1];choices[1]],choices[2]],
                    [[choices[1];choices[2]],choices[2]])
        @test_throws ErrorException E.keep_quotient_block!(E.QuotientCatalog(),:port,altered,family.proof,family.args...)
    end
end

@testset "端点与成员先核认整组效果，再按读法展开" begin
    E=Effects
    f=alias_case(E,4,256)
    input=E.QuotientInput((1,-1,-1),(2,-1,-1),(0,0),1,1,ones(UInt8,1,1024))
    bank=E.QuotientCatalog()
    answers=[E.Edit[(0,0,5,2)],E.Edit[(2048,0,1,2)]]
    E.keep_quotient_block!(bank,:screen,f.choices,f.proof,answers,f.args[2:end]...)
    scan=E.QuotientBindingScan(input)
    @test isempty(E.bound_quotients(bank,scan,:endpoint))
    @test isempty(scan.reads)
    bank=E.QuotientCatalog()
    disabled=[E.Edit[(0,0,1,-1)],E.Edit[(0,0,3,-1)]]
    E.keep_quotient_block!(bank,:port,f.choices,f.proof,disabled,f.args[2:end]...)
    @test isempty(E.bound_quotients(bank,scan,:member))
    @test isempty(scan.reads)
    @test_throws ArgumentError E.bound_quotients(bank,scan,:wrong)
end

@testset "共享商坐标只在当笔原族、顺序与祖先一致时复用" begin
    E=Effects
    a,b,c=[1,1,2,2],[1,2,1,2],[1,1,2,3]
    ids=Dict(a=>1,b=>2,c=>3)
    axis(x,i)=E.QuotientAxis((:public_cell,:at,i),Any[x...],x)
    roots=[[axis(a,1)],[axis(b,2)],[axis(a,3)],[axis(c,4),axis(a,5)]]
    function decode(data;compact=true,n=2,seeds=Set([(1,2),(2,3)]))
        out=E.QuotientChoices[]
        totals=E.decode_quotient_products!(product->push!(out,product),roots,ids,seeds,data,1,n,compact)
        out,totals
    end
    x=[2,1,1,1,3,1,1]
    y=[1,2,1,1]
    z=[1,4,2,1]
    # The middle vector occurs twice. Programs in x and z have the same
    # observed partition but separate construction and licensing scopes.
    detailed=[2;x;y;2;y;z]
    table=[3;x;y;z]
    plain,work=decode(detailed;compact=false)
    shared,reduced=decode([table;2;1;2;2;2;3])
    @test shared==plain
    @test shared[1][2]===shared[2][1]
    @test shared[1][1]!==shared[2][2]
    @test work==(4,5) && reduced==(3,4)
    @test decode([0];n=0)==(E.QuotientChoices[],(0,0))
    @test length(first(decode([0,0];n=1,seeds=Set([()]))))==1
    for broken in (Int[],[-1],[typemax(Int)],[table;2;1;2;2;2],[table;2;1;2;2;2;3;0],
                   [table;2;2;1;2;2;3],[table;2;1;2;2;2;4],[table;2;1;2;2;1;2],
                   [table;2;1;2;2;2;0],[3;x;y;x;2;1;2;2;2;3],[table;-2;1;2;2;2;3],
                   [table;2;1;2;2;2;1],[4;x;y;z;1;3;1;1;2;1;2;2;2;3],
                   [1;0],[1;1;5;1;1],[1;1;1;1;2],[1;1;1;2;1],
                   [1;2;1;1;1;1;1;1],[1;2;1;1;1;2;1;1],[1;2;3;1;1;1;1;1],
                   [1;2;4;1;2;4;2;1],[2;z;1;4;1;1;1;1;1;2])
        @test_throws ErrorException decode(broken)
    end
end
include("v22_port_trials.jl")
include("v22_endpoint_trials.jl")
