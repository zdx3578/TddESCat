using Test,TddESCat

@testset "先验范围内的旧色差集，整组约束、多解与撤证" begin
    T=TddESCat
    function train(a,b,i)
        edits=UInt8[]
        for j in CartesianIndices(a)
            a[j]==b[j] || append!(edits,[j[2]-1,j[1]-1,a[j],b[j]])
        end
        return (;before=a,event_id="e$i",before_id="b$i",views=[(;from_before=edits)])
    end
    function infer(rows,old,value)
        task=T.transport_phase(rows,T.effect_phase(0),[T.effect_cell_changes(only(r.views).from_before) for r in rows])
        return T.infer_effect_transport(task,old,value),task
    end
    function freeze(a)
        e=Dict("event_id"=>"e0","completion"=>"confirmed","sequence"=>1,"response_blob"=>"blob")
        act=Dict("id"=>1)
        obs=T.PublicObservation("test","case",[a],"NOT_FINISHED",0,2,act,[1,2],false)
        return T.freeze_effect_input((;event=e,observation=obs),act)
    end
    firstrow=train(UInt8[1 1 0 0 0],UInt8[2 1 1 0 0],1)
    nextrow=train(UInt8[0 1 0 0 0],UInt8[0 2 1 0 0],2)
    rows=[firstrow,nextrow]
    @test !haskey(last(infer(rows,1,2)),:differences)
    @test first(infer(rows,1,2)).status=="no_common_transport"
    Base.ScopedValues.with(T.EFFECT_DEPARTURES=>true,T.EFFECT_TRANSPORT_GUARDS=>true) do
        proof,task=infer(rows,1,2)
        @test proof.status=="candidate"
        @test proof.good==[(1,0)] && proof.origins==[1,2]
        @test proof.arrival.status=="no_common_transport"
        @test !haskey(task.fibres,1) && isempty(task.projections)
        @test T.infer_effect_transport(task,1,3).status!="candidate"
        @test !haskey(task.fibres,1) && isempty(task.projections)
        @test first(infer(rows[2:2],1,2)).status=="unconfirmed_departure"
        # Two valid ray scales. Their distinct departure sets eliminate one.
        another=train(UInt8[0 1 1 0 0],UInt8[0 2 1 1 0],3)
        p=first(infer([firstrow,another],1,2))
        @test p.good==[(1,0)]
        @test all(r->r.tested==1 && r.members==2,p.samples)
        partial=train(UInt8[1 0 0 1 0],UInt8[2 1 0 1 0],4)
        @test first(infer([rows;partial],1,2)).status=="departure_conflict"
        negative=train(UInt8[0 1 0 0 0],UInt8[0 1 0 0 0],5)
        @test first(infer([rows;negative],1,2)).status=="departure_conflict"
        @test first(infer([rows;train(UInt8[0 1 0 0 0],UInt8[0 3 1 0 0],6)],1,2)).status=="departure_conflict"
        @test !haskey(first(infer(rows,0,1)),:arrival)
        # An ambiguous incoming hypothesis cannot be silently supplanted.
        both=[train(UInt8[0 1 1 0],UInt8[1 1 0 0],7),train(UInt8[2 0 1 1],UInt8[2 1 1 0],8)]
        conflict=first(infer(both,0,1))
        @test conflict.status=="ambiguous_transport" && !haskey(conflict,:arrival)
        result=T.effect_invention_images(rows,(1,-1,-1);transport=true)
        image=only(r for r in result.images if (r.program.old,r.program.value)==(1,2))
        @test image.lowering=="fibre_difference_1"
        @test image.program.transport_version===3 && only(image.program.guards).g===(false,)
        @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(image))))==image
        # Every binary source of this extent, including off-frame pulls,
        # disjoint runs and empty sets. Compare against an explicit set.
        for mask in 0:31
            a=reshape(UInt8[(mask>>i)&1 for i in 0:4],1,5)
            input=freeze(a)
            ref=T.evaluate_effect_image(input,image;direct=true)
            @test Set(keys(ref.table.rows))==Set((i-1,0,2) for i in 1:5 if a[i]==1 && (i==1 || a[i-1]!=1))
            for size in (1,2,5,8)
                actual=T.evaluate_effect_image(input,image;chunk=size)
                @test T.same_relation(ref.table,actual.table)
                @test actual.filtered==count(==(1),a) && actual.projected==count(==(1),a[2:end])
            end
        end
        d=T.derive_effect_decompositions()
        T.withdraw_capability!(d.plan.catalog,:project_0,1)
        @test_throws ErrorException T.evaluate_effect_image(freeze(firstrow.before),image;d=T.derive_effect_decompositions(catalog=d.plan.catalog))
        @test_throws ArgumentError T.evaluate_effect_image(freeze(firstrow.before),image;chunk=0)
        @test_throws ErrorException T.evaluate_effect_image(freeze(zeros(UInt8,5,1)),image)
    end
end

@testset "旧色完整差集的守恒证明及穷举核验" begin
    T=TddESCat
    function trial(a,b)
        delta=Dict{T.Pixel,Int}((i[2]-1,i[1]-1)=>b[i] for i in CartesianIndices(a) if a[i]!=b[i])
        task=T.transport_phase([(;before=a)],T.effect_phase(0),[delta])
        s=T.departure_sample(task,1,2,1)
        @test isempty(task.fibres) && isempty(task.projections)
        return s
    end
    Base.ScopedValues.with(T.EFFECT_DEPARTURES=>true) do
        @test trial(UInt8[1 0 0],UInt8[3 1 0]).status=="mixed_target"
        @test trial(UInt8[1 0 0],UInt8[0 0 0]).status=="unbalanced"
        @test trial(UInt8[0 1 0],UInt8[0 1 0]).status=="unmoved_source"
        @test trial(UInt8[1 0 0 1],UInt8[2 1 1 2]).status=="zero_moment"
        @test trial(UInt8[1 0 0;1 0 0],UInt8[2 1 0;1 0 0]).status=="fractional"
        @test trial(UInt8[1 0 1 0 0],UInt8[2 0 1 0 1]).choices==[(2,0)]
        @test trial(UInt8[1 1 0 0 0],UInt8[2 2 0 1 1]).choices==[(3,0)]
        @test trial(UInt8[1 0 1 0 0],UInt8[2 0 2 1 1]).status=="fractional"
        @test trial(UInt8[1 1 0 0 0 0],UInt8[2 2 1 0 0 1]).status=="no_cover"
        # Independently enumerate partial moves. Every start must be
        # movable. The ray argument predicts exactly the number of
        # nonempty subsets of the in-bounds points for each direction.
        for (h,w,expected) in ((2,3,66),(3,3,368))
            grid=CartesianIndices((h,w))
            trials=0
            bound=0
            for dx in (1-w):(w-1), dy in (1-h):(h-1)
                dx==dy==0 && continue
                step=CartesianIndex(dy,dx)
                inside=[i for i in grid if i+step in grid]
                bound+=2^length(inside)-1
                for mask in 1:(1<<(w*h))-1
                    x=Set(i for (k,i) in enumerate(grid) if !iszero(mask & (1<<(k-1))))
                    movable=intersect(inside,x)
                    starts=setdiff(x,Set(i+step for i in x))
                    issubset(starts,movable) || continue
                    rest=setdiff(movable,starts)
                    for subset in 0:(1<<length(rest))-1
                        moved=union(starts,Set(i for (k,i) in enumerate(rest) if !iszero(subset & (1<<(k-1)))))
                        stable=setdiff(x,moved)
                        landing=Set(i+step for i in moved)
                        isdisjoint(stable,landing) || continue
                        @test isempty(stable)
                        a=UInt8[i in x for i in grid]
                        b=UInt8[i in landing ? 1 : i in starts ? 2 : 0 for i in grid]
                        proof=trial(a,b)
                        @test proof.choices==[(dx,dy)] && proof.tested==1 && proof.members==length(x)
                        trials+=1
                    end
                end
            end
            @test trials==bound==expected
            println((;h,w,verified_partial_translations=trials))
        end
    end
end
