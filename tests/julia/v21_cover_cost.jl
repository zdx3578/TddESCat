using Test,TddESCat,Random

@testset "布尔选列与重绑直接写入的输入签名逐字节符合原协议" begin
    T=TddESCat
    rng=MersenneTwister(9483)
    for width in (0,1,2,3,9,16,63,65), n in (1,3,17)
        definitions=[(;kind="原子",value=i,offset=-i,reference=Symbol("x$i")) for i in 1:width]
        samples=[(;features=rand(rng,Bool,width),expected=rand(rng,Bool)) for i in 1:n]
        operands=[(;event="e-$i",before="p-$i",support=[(i,i+1,UInt8(10))]) for i in 1:n]
        value=(;definitions,samples,operands)
        @test T.projection_wire_safe(value)
        digest=T.response_digest(value)
        @test T.projection_digest(value)==digest
        @test T.policy_projection(samples,definitions,operands).input==digest
        samples[1]=merge(samples[1],(;expected=!samples[1].expected))
        @test T.projection_digest(value)==T.response_digest(value)!=digest
        operands[1].support[1]=(0,0,0x00)
        @test T.projection_digest(value)==T.response_digest(value)
    end
    for atom in (nothing,false,true,:颜色,big(2)^80,typemin(Int),typemax(Int),UInt8(255),
            "换行\n\t\"\\",:x,BitVector((true,false)),Dict("fields"=>[:y,:x]),
            Dict("unknown"=>nothing),Dict("value"=>3.25),[missing],UInt8[0,10,128,254],
            Dict(1=>"numeric name"),Any[(;id="one",record=(3,true)),[4,5],nothing])
        @test T.projection_digest(atom)==T.response_digest(atom)
    end
    for value in (3.25,[missing],Dict(1=>"numeric name"),big(2)^80)
        @test !T.projection_wire_safe(value)
    end
    for n in (typemin(Int),typemax(Int),0,1,-1,2^54+1,-(2^57+3),rand(rng,Int,24)...)
        counts=BigInt[n,1]
        value=(;events=[(;counts,query=:evidence)],gate=Dict("minimum"=>big(n)))
        @test T.projection_wire_safe(value)
        expected=IOBuffer()
        T.compute_wire(expected,T.parse_json(T.JSON.json(value)))
        direct=IOBuffer()
        T.role_wire(direct,value)
        @test take!(expected)==take!(direct)
        original=T.projection_digest(value)
        @test original==T.response_digest(value)
        counts[2]+=1
        @test original!=T.projection_digest(value)==T.response_digest(value)
    end
    for n in (big(typemin(Int))-1,big(typemax(Int))+1)
        @test !T.projection_wire_safe((;counts=[n]))
        @test T.projection_digest((;counts=[n]))==T.response_digest((;counts=[n]))
    end
end

@testset "原位置和删列键均复核完整答案，拒绝篡改与过期见证" begin
    T=TddESCat
    memory=T.RoleCoverMemory()
    function bound(rows)
        result=T.count_key_cover(rows,(2,3),(0,1),(0,1))
        @test T.verified_count_projection(rows,result.proof)
        return result.proof
    end
    Base.ScopedValues.with(T.ROLE_COVER_MEMORY=>memory) do
        rows=[(1,2,3,4),(1,4,3,4),(7,2,3,4),(1,4,7,8)]
        full=bound(rows)
        @test full.selected==[1,2]
        @test !T.verified_count_projection(rows,merge(full,(;deletion=reverse(full.deletion))))
        @test !T.verified_count_projection(rows,merge(full,(;deletion=full.deletion[1:1])))
        for i in eachindex(full.requirements)
            forged=deepcopy(full)
            empty!(forged.requirements[i].columns)
            @test !T.verified_count_projection(rows,forged)
            forged=deepcopy(full)
            push!(forged.requirements[i].columns,first(forged.requirements[i].columns))
            @test !T.verified_count_projection(rows,forged)
        end
        altered=copy(rows)
        altered[1]=(1,2,3,9)
        @test !T.verified_count_projection(altered,full)
        narrow=bound(rows[1:2])
        @test length(narrow.selected)==1
        @test !T.verified_count_projection(rows,narrow)
        emptyproof=bound(rows[1:1])
        @test isempty(emptyproof.selected)
        @test !T.verified_count_projection(rows,emptyproof)
        @test bound(rows)==full
    end
end

@testset "位图的首次求解与原顺序反向删项严格等价" begin
    T=TddESCat
    rng=MersenneTwister(4118)
    for width in 1:16,n in 1:8
        clauses=[sort!(unique!(rand(rng,1:width,rand(rng,1:width)))) for _ in 1:n]
        n>3 && (clauses[2]=copy(clauses[1]))
        original=[(i,i+1) for i in 1:n]
        later=[(2i,2i+1) for i in 1:n]
        memory=T.RoleCoverMemory()
        for (i,ids) in enumerate((original,later))
            choice=T.solve_distinction_cover(memory,clauses,ids)
            result=T.bind_role_template(choice,ids)
            @test result==T.minimal_distinction_cover(clauses;sources=ids)
            @test memory.rebound==i-1
            empty!(result.selected)
            empty!(result.requirements[1].columns)
            empty!(result.deletion)
        end
    end
    # Equal cardinalities need lexicographic comparison of column lists.
    # Numeric bit-mask order would select a different first witness.
    memory=T.RoleCoverMemory()
    rows=[[2,3],[1,16],[3,16],[1,2],[1,16]]
    ids=[(i,i+1) for i in eachindex(rows)]
    @test T.bind_role_template(T.solve_distinction_cover(memory,rows,ids),ids)==
        T.minimal_distinction_cover(rows;sources=ids)
    @test_throws ErrorException T.packed_role_template(UInt128(1)<<16)
    # The old signature covers the record order and repeated positions.
    for n in (0,1,2,16,64)
        rows=[(i%2,-i,typemax(Int),typemin(Int)) for i in 1:n]
        n>=2 && (rows[end]=first(rows))
        event,before="事件\n签名","前件"
        prior=[(;event,before,context=(a,b),inputs=(;x,y),answer=(x,y)) for (x,y,a,b) in rows]
        @test T.receipt_input_digest(rows,event,before)==T.response_digest(prior)
    end
end
