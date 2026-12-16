using Test, TddESCat

@testset "作用准备按当前关段与真实前驱重建" begin
    T=TddESCat
    obs=(;frames=[zeros(UInt8,2,2)],levels_completed=3,available_actions=[1],state="NOT_FINISHED")
    context=T.relation_context(obs)
    function candidates(;level=3,attempt=1,producer=1,previous=1,all_levels=true)
        agenda=T.RelationAgenda()
        for (i,id,origin,target,stage,trial,parent) in (
                (1,producer,context,"prepared",level,attempt,0),(2,2,"prepared","changed",3,1,previous))
            action=Dict("id"=>id)
            effects=T.PublicEffects("r$i","r$(i-1)",action,1,1,[],[],[],Dict(),true,0,[],[])
            row=T.RelationSample(effects,stage,trial,origin,target,target,parent,i,"NOT_FINISHED",false,false,
                [id],nothing,nothing,nothing,NamedTuple[])
            push!(agenda.samples,row)
            agenda.visits[(origin,T.action_key(action))]=[i]
            agenda.previous=i
        end
        result=NamedTuple[]
        T.effect_preparations!(result,agenda,obs;all_levels)
        return result
    end
    @test only(candidates()).condition.second=="r2"
    @test isempty(candidates(;all_levels=false))
    @test isempty(candidates(;level=2))
    @test isempty(candidates(;attempt=2))
    @test isempty(candidates(;producer=7))
    @test isempty(candidates(;previous=0))
end
