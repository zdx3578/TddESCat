module V22SpecialEffects
using TddESCat,Test
const T=TddESCat
const KERNEL=normpath(joinpath(@__DIR__,"../../target/release/factor-kernel"))

@testset "复用角色证明前核对身份、变量含义与现场赋值" begin
    worker=T.ComputeWorker(Cmd([KERNEL]))
    memo=Dict{Tuple,NamedTuple}()
    examples=NamedTuple[]
    try
        function answer(id,x,color,ref; family=:pigment,scope=:bound)
            board=zeros(UInt8,8,8)
            board[3,x+1]=color
            part=(;family,basis=T.ColorCell[(x,2,4)])
            proposal=(;tests=[(;key=id,scope,fragments=[part])])
            proof=T.role_factor_proof!(worker,proposal,(frames=[board],),ref;memo)
            @test proof.receipt==ref && proof.role_query.version==1 && proof.role_query.evaluation_ns>=0
            @test length(proof.compiled)==2 && all(row->row.scope["snapshot"]==proof.proved_at,proof.compiled)
            @test proof.value["entailed"]== (color==4)
            push!(examples,(;id,x,color,ref,proof,family,scope))
            return proof
        end
        original=answer("a",0,4,"p1")
        id=worker.request_id
        translated=answer("a",2,4,"p2")
        @test translated.reused && translated.role_query==original.role_query
        @test translated.proved_at=="p1" && worker.request_id==id
        @test !answer("b",2,4,"p3").reused
        @test !answer("a",2,4,"p4";family=:translation).reused
        @test !answer("a",2,4,"p5";scope=:replicated).reused
        bad=answer("a",2,3,"p6")
        @test !bad.reused && bad.binding==(0,0,4)
        @test !answer("a",2,4,"p7").reused
        missing=(;tests=[(;scope=:bound,fragments=[nothing])])
        @test T.role_factor_proof!(worker,missing,(;frames=[]),"absent";memo).semantic_status=="unknown"
        close(worker)
        worker=T.ComputeWorker(Cmd([KERNEL]))
        @test !answer("a",2,4,"p8").reused
        @test examples[end].proof.compiled[1].handle["session"]!=original.compiled[1].handle["session"]
        # Same Boolean relation, all input assignments and both literal polarities.
        enc=T.finite_encoding((0:1,0:1,0:1))
        models=[(0,0,1),(0,1,1),(1,0,0)]
        assignments=[(x,y,z) for x=0:1 for y=0:1 for z=0:1]
        rows=[(;literals=T.encode_factor_row(enc,m)) for m in models]
        bits=[2,1,0,1,2]
        batches=NamedTuple[]
        for order in ([0,1,2],[2,0,1],[1,2,0])
            layout=merge(enc.layout,(;order))
            formula=T.factor_rows(enc,models)
            target=T.factor_rows(enc,models[1:1])
            literals=[(;bit) for bit in bits]
            plan=(;layout,rows,literals,formula,target)
            request="order-"*join(order)
            diagram=T.require_compute_value(T.compute_request!(worker,request,"compile_bool",(;layout,formula)))
            input=[T.encode_factor_row(enc,m) for m in assignments]
            truth=T.require_compute_value(T.compute_request!(worker,request,"evaluate_bool_batch",
                (;value=diagram,assignments=input)))
            @test truth==[a in models for a in assignments]
            T.require_compute_value(T.compute_request!(worker,request,"release",(;value=diagram,)))
            calls=NamedTuple[]
            kernel=Base.ScopedValues.with(T.FACTOR_COST_CALLS=>calls) do
                T.count_literal_kernel((;plan,request,cutoff="frozen"),worker)
            end
            @test kernel.answer==T.count_bound_literal_rows(plan)
            @test length(calls)==5 && length(kernel.response.value["literals"])==length(unique(bits))
            push!(batches,(;order,request,truth,kernel.answer,raw=kernel.response.value,calls))
        end
        board=fill(0x08,5,12)
        board[3,3:6].=0x0b
        board[3,7:10].=0x06
        binding=T.MeterBinding(T.MeterFace(T.Window(2,2,8,1),0x0b,0x08,"face"),0x06,false,"calibration")
        meters=NamedTuple[]
        for (basis,mixed) in ((4,false),(5,false),(4,true))
            part=(;family=:measurement,instance=T.meter_identity(binding),binding,basis)
            parts=NamedTuple[part]
            mixed && push!(parts,(;family=:pigment,basis=T.ColorCell[(2,2,11)]))
            proposal=(;tests=[(;key="meter",scope=:bound,fragments=parts)])
            proof=T.role_factor_proof!(worker,proposal,(frames=[board],),"m$basis";memo)
            @test proof.value["entailed"]==(basis==4)
            @test length(get(proof,:meter_proof,proof).compiled)==2
            roles=[(;p.family,port=T.program_input(p)) for p in parts]
            push!(meters,(;contract=(;producer="meter",scope=:bound,roles),proof))
            bad=(;tests=[(;scope=:bound,fragments=[merge(part,(;instance="switched"))])])
            @test T.role_factor_proof!(worker,bad,(frames=[board],),"bad").semantic_status=="unknown"
        end
        isempty(ARGS) || T.atomic_json(only(ARGS),(;examples,models,bits,batches,meters))
    finally
        close(worker)
    end
end
end
