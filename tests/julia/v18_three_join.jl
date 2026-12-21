using Test
using TddESCat

@testset "三表查询输出按列、行见证与完成见证规范化" begin
    table=(;columns=[("Integer","before")],rows=Dict((2,)=>"b",(10,)=>"a"),
        enumerated=true,domain_complete=true,witnesses_complete=true,completion_ref="c")
    digest=TddESCat.three_join_output_digest(table)
    # Shared finite algebra vector with test_v18_three_join.py.
    @test digest=="a655c3219d85eee8ac6b9c3c4630b8d0b324058c2fba868e848a3482b97e39be"
    @test digest==TddESCat.three_join_output_digest(merge(table,(rows=Dict((10,)=>"a",(2,)=>"b"),)))
    @test digest!=TddESCat.three_join_output_digest(merge(table,(rows=Dict((2,)=>"a",(10,)=>"b"),)))
    @test digest!=TddESCat.three_join_output_digest(merge(table,(completion_ref="d",)))
end

@testset "正关系三表收缩保留原始行和投影前的全部支持" begin
    # Finite binary columns. No public observations or receipts.
    a=[(0,0),(1,0),(0,1)]
    b=[(0,0),(0,1),(1,0)]
    c=[(0,),(1,)]
    inner=Dict("shared"=>[(1,0)],"output"=>[0,3],"distinct"=>Tuple{Int,Int}[])
    for bridge in 0:1, trim in (false,true), mask in 1:7
        outer=Dict("shared"=>[(bridge,0)],"output"=>[0],
            "distinct"=>trim ? [(0,1)] : Tuple{Int,Int}[])
        rows=(a,[b[i] for i in eachindex(b) if !iszero(mask & (1<<(i-1)))],c)
        path=TddESCat.three_join_keys(rows,inner,outer)
        triples=NTuple{3,Int}[]
        contributors=Dict{Tuple,Set{Tuple{Int,Int}}}()
        matches=Set{Tuple{Tuple,Int}}()
        for (i,left) in pairs(a), (j,middle) in pairs(rows[2]), (k,right) in pairs(c)
            left[2]==middle[1] || continue
            p=(left[1],middle[2])
            p[bridge+1]==only(right) || continue
            push!(triples,(i,j,k))
            trim && p[1]==p[2] && continue
            push!(get!(Set{Tuple{Int,Int}},contributors,p),(i,j))
            push!(matches,(p,k))
        end
        @test path.middle==bridge+1
        @test TddESCat.verified_join_triples(path,triples)
        @test !TddESCat.verified_join_triples(path,triples[2:end])
        @test !TddESCat.verified_join_triples(path,[triples;first(triples)])
        wrong=copy(triples)
        wrong[1]=(1,1,0)
        @test !TddESCat.verified_join_triples(path,wrong)
        @test TddESCat.join_triple_rows(rows,inner,outer,triples)==(;contributors,matches)
    end
    @test isnothing(TddESCat.three_join_keys((a,b,c),inner,Dict("shared"=>[(0,0),(1,0)])))
    @test isnothing(TddESCat.three_join_keys((a,b,c),inner,Dict("shared"=>Tuple{Int,Int}[])))
    @test isnothing(TddESCat.three_join_keys((a,b,Tuple[]),inner,inner))
end

@testset "三表首发和复核的计费先验不被字典见证覆盖" begin
    T=TddESCat
    scope=T.RelationScope("join","columns","terms","integer","before")
    live=T.RelationEvaluation(scope,Dict{String,Int}(),1)
    trial=T.RelationEvaluation(scope,Dict{String,Int}(),1)
    a=T.relation_witness!(live,"literal",();detail=1)
    @test a==T.relation_witness!(trial,"literal",();detail=1)
    b=T.relation_witness!(trial,"literal",();detail=2)
    @test live.witnesses[a]!==trial.witnesses[a] && !haskey(live.witnesses,b)
    original=(;total=merge(T.EMPTY_COMPRESSION_COSTS,(direct_ns=17,alternative_ns=11)))
    repeat=(;total=merge(original.total,(direct_ns=21,verification_ns=8)))
    @test T.accept_three_join!(live,trial,nothing,original)==original.total
    @test live.witnesses==trial.witnesses
    delta=merge(T.EMPTY_COMPRESSION_COSTS,(direct_ns=4,verification_ns=8))
    @test T.accept_three_join!(live,trial,original,repeat)==delta
    @test T.accept_three_join!(live,live,original,repeat)==delta
    trial.witnesses[a]=trial.witnesses[b]
    @test_throws ErrorException T.accept_three_join!(live,trial,original,repeat)
end

@testset "按共同触发键保留支持，计入实际第二读与身份索引" begin
    T=TddESCat
    @test T.THREE_JOIN_VERSION=="exact-row-triples/v3"
    # Repeated keys / equal rows and impossible paths, both middle sides.
    pool=[(0,),(1,),(1,),(2,)]
    for first in 0:15,last in 0:15,m in (1,2)
        x=[row for (i,row) in pairs(pool) if !iszero(first & (1<<(i-1)))]
        z=[row for (i,row) in pairs(pool) if !iszero(last & (1<<(i-1)))]
        y=[(1,),(2,),(1,),(3,),(0,)]
        w=[(0,),(1,),(0,),(2,),(3,)]
        path=(;middle=m,first_key=m==1 ? (y,x) : (x,y),next_key=w,last_key=z)
        plan=T.selective_join_plan(path)
        answer=T.indexed_join_triples(path,plan)
        all_rows=[m==1 ? (j,i,k) : (i,j,k) for i in eachindex(x) for j in eachindex(y) for k in eachindex(z)
            if x[i]==y[j] && w[j]==z[k]]
        @test plan.sizes==T.three_join_size(path)
        @test answer.triples==sort!(all_rows)
        @test answer.index.first==sort!(unique([a[3-m] for a in all_rows]))
        @test answer.index.last==sort!(unique([a[3] for a in all_rows]))
        @test plan.support.stopped==findall(r->r ∉ x,y)
        @test plan.support.excluded==[j for j in eachindex(y) if y[j] in x && w[j] ∉ z]
        if !isempty(plan.support.live)
            pop!(plan.support.live)
            @test isnothing(T.indexed_join_triples(path,plan))
        end
    end
end
