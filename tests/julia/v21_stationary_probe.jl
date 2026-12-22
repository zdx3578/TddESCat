using Test,TddESCat

@testset "两个不同位置的完整静止回执只改变实验先后，不生成动作或控制许可" begin
    T=TddESCat
    function scene(x;side=false)
        a=fill(0x00,7,12)
        a[3,1+x]=0x03
        side && (a[4,1+x]=0x05)
        return a
    end
    function image(name,prior,id,frames)
        obs=T.PublicObservation("test","g",frames,"NOT_FINISHED",0,4,Dict("id"=>id),[1,2],false)
        return (;event=Dict("event_id"=>name,"before_ref"=>prior),observation=obs)
    end
    model=T.SpatialLearning()
    model.role=T.ColorCell[(0,0,3)]
    model.role_reads=["before","displaced"]
    model.offsets[1]=Dict((1,0)=>["displaced"])
    observations=Dict{String,T.PublicEffects}()
    control=T.VisualControl()
    menu=(;ranked=[(;action=Dict("id"=>id)) for id in (2,1)])
    function visit(n,x;frames=[scene(x)])
        prior=image("p$n","old",1,[scene(x)])
        after=image("e$n","p$n",2,frames)
        effects=T.observed_effects(prior,after)
        T.observe_spatial!(model,prior,after,effects)
        observations[effects.event_id]=effects
    end
    function inspect(;frame=scene(7),previous=1,decision=menu)
        obs=image("now","old",previous,[frame]).observation
        offer=T.spatial_experiment(model,obs,decision)
        @test offer.reason=="test_unbound_spatial_action" && offer.id==2
        T.vary_spatial_probe(control,model,obs,decision,"now",:original,offer,observations)
    end
    visit(1,2)
    visit(2,2)
    @test isnothing(inspect().review)
    visit(3,4)
    alt=inspect()
    @test alt.review.changed && alt.choice.id==1 && alt.choice.destination==(8,2)
    @test alt.review.basis.id==2 && alt.review.proposed==1
    @test [s.event for s in alt.review.basis.witnesses]==["e1","e3"]
    @test !haskey(model.offsets,2) && !haskey(model.trials,((7,2),2))
    @test isnothing(inspect(frame=scene(7;side=true)).review)
    @test isnothing(inspect(previous=2).review)
    @test isnothing(inspect(previous=7).review)
    @test isnothing(inspect(frame=scene(0)).review)
    deferred=inspect(decision=(ranked=menu.ranked[1:1],))
    @test !deferred.review.changed && deferred.ticket===:original && deferred.choice.id==2
    third=pop!(observations,"e3")
    @test isnothing(inspect().review)
    observations["e3"]=third
    model.unlocalized[2]=Dict(((0,0),"context")=>"missing")
    @test isnothing(inspect().review)
    delete!(model.unlocalized,2)
    # A transient, remote effect can leave both the role and the final
    # frame unchanged. It is still a counterexample to the comparison.
    flashed=scene(6)
    flashed[7,12]=0x09
    visit(4,6;frames=[flashed,scene(6)])
    @test isnothing(inspect().review)
end
