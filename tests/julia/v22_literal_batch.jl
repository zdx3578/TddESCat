module BoundLiteralTests
using Test, TddESCat
const T=TddESCat
const ROOT=normpath(joinpath(@__DIR__,"../.."))

@testset "决策图变量重排与重复字面量逐个重绑" begin
    worker=T.ComputeWorker(Cmd([joinpath(ROOT,"target/release/factor-kernel")]))
    try
        encoding=T.finite_encoding((0:1,0:1,0:1))
        models=[(0,1,0),(0,0,0),(1,1,0),(1,0,0)]
        rows=[(;literals=T.encode_factor_row(encoding,m)) for m in models]
        formula=T.factor_rows(encoding,models)
        target=T.factor_rows(encoding,models[1:1])
        for order in ([0,1,2],[2,1,0],[1,2,0]), bits in ([2,0,1],[1,0,2,1,0],[2,2,2])
            layout=merge(encoding.layout,(;order))
            literals=[(;bit) for bit in bits]
            plan=(;layout,rows,literals,formula,target)
            request="bound-"*join(order)*"-"*join(bits)
            kernel=T.count_literal_kernel((;plan,request,cutoff="prefix"),worker)
            @test T.compute_has_value(kernel.response)
            @test kernel.answer==T.count_bound_literal_rows(plan)
            @test [r["bit"] for r in kernel.response.value["literals"]]==unique(bits)
            @test [r["bit"] for r in kernel.answer["literals"]]==bits
            for (row,bit) in zip(kernel.answer["literals"],bits)
                @test T.scored_bound_literal(row,length(models))==count(m->m[bit+1]!=models[1][bit+1],models)
            end
            if !allunique(bits)
                @test kernel.answer!==kernel.response.value
                @test first(kernel.answer["literals"])!==first(kernel.response.value["literals"])
            end
        end
    finally
        close(worker)
    end
end
end
