using Test,TddESCat

@testset "重复操作数的有限连接与逐行规范编码给出相同的全部凭证" begin
    T=TddESCat
    scope=T.RelationScope("局\n一","before-\"01","公开\\帧","comparison","before")
    function run(plain,distinct,output,shared;withdraw=false)
        env=T.RelationEvaluation(scope,Dict("a"=>1,"b"=>2),3)
        ys=Dict{Tuple,String}()
        for j in 0:16
            row=(j,string("field\n\t\"",j,"\\值"))
            ys[row]=T.relation_witness!(env,"cell",();detail=row,events=[iseven(j) ? "a" : "b"])
        end
        complete=T.relation_witness!(env,"observed",values(ys))
        table=T.RelationTable([("Integer","before"),("String","before")],scope,ys,true,true,true,complete)
        if withdraw
            push!(env.withdrawn,"a")
        end
        layout=Dict{String,Any}("shared"=>shared,"distinct"=>distinct,"output"=>output)
        result=Base.ScopedValues.with(T.INGESTION_JOIN_REUSE=>(plain ? Ref{Any}(nothing) : nothing)) do
            T.exact_relation_join(env,table,table,layout)
        end
        result2=T.exact_relation_join(env,table,table,deepcopy(layout))
        @test T.same_relation(result,result2)
        return result,env
    end
    for output in ([0],[3,2,0]), distinct in (Tuple{Int,Int}[],[(0,2)],[[0,2]]), withdraw in (false,true)
        expected,b=run(true,distinct,output,Tuple{Int,Int}[];withdraw)
        result,e=run(false,distinct,output,Tuple{Int,Int}[];withdraw)
        @test T.same_relation(expected,result)
        @test e.witnesses==b.witnesses
        @test all(id->T.relation_support(e,id).valid,values(result.rows))
    end

    env=T.RelationEvaluation(scope,Dict{String,Int}(),1)
    valueset=[(),(1,),("x\n",),(true,false),("中文",Dict("k"=>[3,4]))]
    matrix=[[0,1]]
    output=[0]
    distinct=Tuple{Int,Int}[]
    w=T.JoinOperands(env,matrix,output,distinct,length(valueset),length(valueset))
    refs=[T.relation_witness!(env,"literal",();detail=row) for row in valueset]
    for (l,a) in pairs(valueset), (r,b) in pairs(valueset)
        detail=[matrix,output,distinct,(a...,b...)]
        actual=T.join_conjunction!(env,w,l,r,a=>refs[l],b=>refs[r],detail)
        @test T.relation_witness!(env,"and",[refs[l],refs[r]];detail)==actual
        before=deepcopy(env.witnesses[actual])
        env.witnesses[actual]["scope"]=["forged"]
        @test_throws ErrorException T.join_conjunction!(env,w,l,r,a=>refs[l],b=>refs[r],detail)
        env.witnesses[actual]=before
    end
    missing=T.JoinOperands(env,matrix,output,distinct,1,1)
    @test_throws ErrorException T.join_operand!(env,missing.left,1,(),"unbound")
end
