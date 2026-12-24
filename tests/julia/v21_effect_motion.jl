using Test,TddESCat

@testset "局部位移由整题反演，独立组件覆盖和签名不足时拒答" begin
    T=TddESCat
    function train(a,b,i)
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
    function infer(rows,old,value)
        task=T.transport_phase(rows,T.effect_phase(0),[T.effect_cell_changes(only(r.views).from_before) for r in rows])
        return T.infer_effect_transport(task,old,value),task
    end
    r1=train(UInt8[1 0 0 1 0;1 0 0 0 0],UInt8[2 1 0 1 0;2 1 0 0 0],1)
    r2=train(UInt8[1 1 0 1 0;0 0 0 0 0],UInt8[2 1 1 1 0;0 0 0 0 0],2)
    rows=[r1,r2]
    Base.ScopedValues.with(T.EFFECT_DEPARTURES=>true,T.EFFECT_TRANSPORT_GUARDS=>true) do
        @test first(infer(rows,0,1)).arrival.refinement.status=="partial_disagreement"
        @test first(infer(rows,1,2)).status=="departure_conflict"
        @test !haskey(last(infer(rows,1,2)),:partitions)
        Base.ScopedValues.with(T.EFFECT_MOTION=>true) do
            before,task=infer(rows,0,1)
            @test before.status=="candidate" && before.origins==[1,2]
            @test before.good==[(1,0)] && before.selection.arrival
            @test only(before.selection.trials).fixed==[(1,)]
            after=T.infer_effect_transport(task,1,2)
            @test after.status=="candidate" && !after.selection.arrival
            @test length(task.partitions)==1 && before.selection.trials===after.selection.trials
            @test only(after.selection.trials).selected==[1]
            @test only(only(after.selection.trials).guards).origins==[1,2]
            @test first(infer(rows[1:1],0,1)).status!="candidate"
            mixed=train(r1.before,UInt8[2 1 0 1 0;1 0 0 0 0],3)
            @test first(infer([rows;mixed],1,2)).selection.status=="mixed_component"
            changed=train(r1.before,UInt8[2 1 0 1 0;3 1 0 0 0],4)
            @test first(infer([rows;changed],1,2)).status!="candidate"
            ambiguous=first(infer([r2;merge(r2,(;event_id="e5"))],1,2))
            @test ambiguous.selection.status=="unresolved_direction"
            result=T.effect_invention_images(rows,(1,-1,-1);transport=true)
            @test length(result.images)==2
            d=T.derive_effect_decompositions()
            for image in result.images
                p=image.program
                @test image.lowering=="component_flow_1" && p.transport_version===4
                @test only(only(p.readers).fields).algebra.merge=="add"
                @test T.check_effect_image(image,d)
                @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(image))))==image
                route=image.path.route
                w=route.transport
                trial=last(w.selection.trials)
                for patch in ((;fixed=[only(only(p.guards).g)]),(;guards=[(;g=((2,),),origins=[1,3])]),
                              (;fixed=[(true,)]),(;selected=[0]))
                    badfit=merge(w.selection,(;trials=[merge(trial,patch)]))
                    badroute=merge(route,(;transport=merge(w,(;selection=badfit))))
                    @test_throws ErrorException T.motion_program(badroute,d)
                end
                bad=merge(only(p.readers),(;source=7))
                @test_throws ErrorException T.check_effect_image(merge(image,(;program=merge(p,(;readers=[bad])))),d)
                @test_throws ArgumentError T.evaluate_effect_image(freeze(r1.before),image;chunk=0)
                for row in rows
                    input=freeze(row.before)
                    edits=T.effect_cell_changes(only(row.views).from_before)
                    expected=Set((x,y,w) for ((x,y),w) in edits if w==p.value)
                    @test Set(keys(T.evaluate_effect_image(input,image;d).table.rows))==expected
                end
                # All masks in this binding, including moving into a
                # stationary part, unknown signatures and off-frame landings.
                for bits in 0:1023
                    frame=reshape(UInt8[(bits>>i)&1 for i in 0:9],2,5)
                    input=freeze(frame)
                    groups=[Set((x,y) for (x,y,c) in g) for g in T.color_components(frame,4).groups if first(g)[3]==1]
                    src=Set((i[2]-1,i[1]-1) for i in findall(!iszero,frame))
                    moved=Set(q for g in groups if length(g)==2 for q in g)
                    land=Set((x+1,y) for (x,y) in moved)
                    valid=all(g->length(g)<=2,groups) && all(q->q[1]<5,land) && isdisjoint(land,setdiff(src,moved))
                    target=valid ? (p.old==0 ? setdiff(land,src) : setdiff(moved,land)) : Set{T.Pixel}()
                    ref=T.evaluate_effect_image(input,image;direct=true,d)
                    @test Set(keys(ref.table.rows))==Set((x,y,p.value) for (x,y) in target)
                    for chunk in (1,3,10)
                        out=T.evaluate_effect_image(input,image;d,chunk)
                        @test T.same_relation(out.table,ref.table)
                        @test (out.projected,out.updates,out.filtered)==(ref.projected,ref.updates,length(src))
                    end
                end
            end
            T.withdraw_capability!(d.plan.catalog,:project_0,1)
            @test_throws ErrorException T.evaluate_effect_image(freeze(r1.before),first(result.images);
                d=T.derive_effect_decompositions(catalog=d.plan.catalog))
        end
    end
end

@testset "从相同计数细分出需要保留的投影集合" begin
    T=TddESCat
    horizontal=[(0,0),(1,0)]
    vertical=[(4,0),(4,1)]
    examples=[(;group,j,move=group==horizontal) for j in 1:2 for group in (horizontal,vertical)]
    learned=T.separate_motion_groups(examples,4)
    @test learned.status=="candidate" && learned.ambiguity==(1,2)
    @test learned.selected==[2] && only(learned.guards).g==((2,),)
    @test T.motion_field(2).algebra.merge=="union"
    clash=merge(examples[1],(;j=3,move=false))
    @test T.separate_motion_groups([examples;clash],4).status=="unseparated_components"
    @test T.separate_motion_groups(examples[1:2],4).status=="sparse_motion"
    for arity in (4,8),mask in 0:511
        a=reshape(UInt8[(mask>>i)&1 for i in 0:8],3,3)
        groups=T.motion_groups(a,1,arity;chunk=2)
        ref=T.motion_groups(a,1,arity;direct=true)
        @test map(sort,groups)==ref
        for axis in 0:2, group in groups
            field=T.motion_field(axis)
            @test T.motion_read(group,field,true)==T.motion_read(group,field,false)
        end
    end
    @test_throws ArgumentError T.motion_groups(UInt8[0 1],1,6)
end
