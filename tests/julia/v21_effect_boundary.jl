using Test,TddESCat

@testset "相同几何义务的落点读数、处理器合成和真实读取次数" begin
    T=TddESCat
    function sample(a,b,i)
        edits=UInt8[]
        for j in CartesianIndices(a)
            a[j]==b[j] || append!(edits,[j[2]-1,j[1]-1,a[j],b[j]])
        end
        return (;before=a,event_id="e$i",before_id="b$i",views=[(;from_before=edits)])
    end
    function freeze(a)
        e=Dict("event_id"=>"e0","completion"=>"confirmed","sequence"=>1,"response_blob"=>"blob")
        act=Dict("id"=>1)
        obs=T.PublicObservation("test","case",[a],"NOT_FINISHED",0,2,act,[1,2],false)
        return T.freeze_effect_input((;event=e,observation=obs),act)
    end
    function example(rows)
        result=T.effect_invention_images(rows,(1,-1,-1);transport=true)
        return only(x for x in result.images if x.program.old==1 && x.program.value==2)
    end
    a=UInt8[1 0 0 1 0;1 0 0 0 0]
    b=UInt8[1 1 0 1 0;0 0 0 0 0]
    c=UInt8[1 4 0 1 0;1 4 0 0 0]
    rows=[sample(a,UInt8[2 1 0 1 0;2 1 0 0 0],1),sample(b,UInt8[2 1 1 1 0;0 0 0 0 0],2),sample(c,c,3)]
    d=UInt8[1 0;1 0;1 4]
    e=UInt8[1 0;1 4;1 4]
    f=UInt8[2 1;2 1;2 1]
    counts=[sample(d,f,4),sample(reverse(d;dims=1),f,5),sample(e,e,6)]
    function study(rows)
        task=T.transport_phase(rows,T.effect_phase(0),[T.effect_cell_changes(only(r.views).from_before) for r in rows])
        T.infer_effect_transport(task,1,2)
    end
    Base.ScopedValues.with(T.EFFECT_TRANSPORT_GUARDS=>true,T.EFFECT_DEPARTURES=>true,T.EFFECT_MOTION=>true) do
        @test study(rows).selection.status=="unseparated_components"
        @test study(counts).selection.status=="unseparated_components"
        Base.ScopedValues.with(T.EFFECT_BOUNDARY=>true) do
            for (examples,kind) in ((rows,"presence"),(counts,"count"))
                image=example(examples)
                @test image.lowering=="guarded_flow_1" && image.program.transport_version===5
                r=only(image.program.readers)
                request=only(field for field in r.fields if haskey(field,:kind))
                @test request.kind==kind && request.colour==0
                fit=last(image.path.route.transport.selection.trials)
                @test (kind=="presence")==isnothing(fit.ambiguity)
                @test fit.status=="candidate" && !isempty(fit.witnesses)
                @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(image))))==image
                @test_throws ErrorException T.checked_boundary_reader(r,((;test="yes",left=0,right=0),))
                @test_throws ErrorException T.checked_boundary_reader(merge(r,(;fields=[T.motion_field(0)])),r.code)
                for s in examples
                    input=freeze(s.before)
                    edits=T.effect_cell_changes(only(s.views).from_before)
                    expected=Set((x,y,w) for ((x,y),w) in edits if w==2)
                    ref=T.evaluate_effect_image(input,image;direct=true)
                    @test Set(keys(ref.table.rows))==expected
                    @test ref.boundary.positions==ref.boundary.examined
                    for width in (1,3,9)
                        out=T.evaluate_effect_image(input,image;chunk=width)
                        work=out.boundary
                        @test T.same_relation(ref.table,out.table)
                        @test work.replies==work.existence+work.numeric
                        @test work.positions==out.filtered && work.examined<=work.positions
                        if kind=="count"
                            @test work.numeric==1 && work.short==0 && work.examined==3
                        else
                            @test work.existence==2 && work.numeric==0
                        end
                    end
                end
            end
            image=example(rows)
            r=only(image.program.readers)
            good=T.evaluate_effect_image(freeze(a),image)
            @test good.boundary.short==1 && good.boundary.examined==2 && good.boundary.positions==3
            @test T.evaluate_effect_image(freeze(c),image).boundary.short==0
            # Same geometry, same context and contradictory outcomes. Stop
            # at the two actual components with no traversal of later rows.
            clash=study([rows[1],rows[2],sample(a,a,7),rows[3]])
            @test clash.selection.status=="equal_destination"
            @test last(clash.selection.trials).observations==2
            @test last(clash.selection.trials).sites==4
            # Both predicates consume one gather. Finishing the existence
            # consumer must not suppress the remaining count obligation.
            fields=[(;kind="presence",colour=0),(;kind="count",colour=0)]
            cond=T.boundary_conditions(fields)
            fit=T.fit_handler_decision(T.handler_cells(cond),T.DiscoveryWork(10000))
            reader=T.checked_boundary_reader(merge(r,(;fields)),fit.code)
            meter=T.BoundaryMeter()
            sig=T.boundary_signature!(meter,freeze(a),a,[(0,0),(0,1)],reader)
            @test sig.key==(1,2) && sig.updates==3
            @test meter.examined==2 && meter.short==1 && meter.replies==2
            @test_throws ErrorException T.boundary_condition("after")
            input=freeze(a)
            bad=merge(input,(;scope=merge(input.scope,(;purpose="dispatch"))))
            @test_throws ErrorException T.boundary_signature!(T.BoundaryMeter(),bad,a,[(0,0)],reader)
            @test T.boundary_colour(a,(0,0),(-1,0)) == -1
        end
    end
end
