using Test, TddESCat

# Pure finite computations. No game receipts or progress events are created.
@testset "维度比较保留定义、版本、部分域和两侧反例" begin
    T=TddESCat
    def(unit="cell";version=1)=T.DimensionDefinition(:support,:object,unit;version,comparison=:subset)
    scope(d,members)=T.order_value(d,"reference",members)
    left=scope(def(),[("left",2),("right",4)])
    right=scope(def(),[("left",4),("right",2)])
    comparison=T.compare_dimension_scopes(left,right)
    @test comparison.relation==:incomparable
    @test comparison.forward.witness in setdiff(left.known,right.known)
    @test comparison.backward.witness in setdiff(right.known,left.known)
    for d in (def("pixel"),def(;version=2))
        @test T.compare_dimension_scopes(left,scope(d,[])).forward.reason==:incompatible_definition
    end
    foreign=T.order_value(def(),"unknown",[])
    @test T.compare_dimension_scopes(left,foreign).forward.reason==:missing_domain_map
    undeclared=scope(:new_reader,[1])
    @test T.compare_dimension_scopes(undeclared,undeclared).forward.reason==:undeclared_comparison
    @test T.order_truth(undeclared,undeclared)==T.unknown_truth

    partition=T.DimensionDefinition(:answers,:input,"class";comparison=:refines)
    fine=scope(partition,[(1,1),(2,2),(3,3)])
    coarse=scope(partition,[(1,false),(2,false),(3,true)])
    @test T.compare_dimension_scopes(fine,coarse).relation==:strictly_finer
    partial=T.order_value(partition,"reference",[(1,false),(2,false)];possible=nothing)
    @test T.order_truth(fine,partial)==T.unknown_truth
    @test T.compare_dimension_scopes(partial,fine).forward.witness==("1","2")
    @test_throws ArgumentError T.order_truth(scope(partition,[(1,2),(1,3)]),coarse)

    index=T.AssociationOrders()
    T.revise_order!(index,"coarse",coarse,Dict("x"=>1);reads=["reader"])
    T.close_order_domain!(index,:answers,"reference")
    answer=T.query_orders(index,[(value=fine,)])
    @test answer.complete && answer.rows==[Dict("x"=>1)]
    checkpoint=T.order_checkpoint(index)
    restored=T.restore_orders(T.parse_json(T.canonical_bytes(checkpoint)))
    @test T.order_checkpoint(restored)==checkpoint
    @test T.invalidate_order_read!(restored,"reader")==Set(["coarse"])
    @test !T.orders_current(restored,answer)
    @test !T.query_orders(restored,[(value=fine,)]).complete
    @test T.query_orders(restored,[(value=fine,)]).unknown==answer.rows
    # Built-in postings must never prune a different unit or an unsupported comparison.
    custom=T.DimensionDefinition(:set,:support,"square";comparison=:subset)
    T.revise_order!(index,"other",scope(custom,[4]),Dict("x"=>2))
    T.revise_order!(index,"ordinary",scope(:set,[5]),Dict("x"=>3))
    q=scope(:set,[6])
    @test T.query_orders(index,[(value=q,)]).unknown==[Dict("x"=>2)]
    @test length(T.query_orders(index,[(value=q,mode=:refines)]).unknown)==2
end

@testset "计量分歧、缺读和阈值分别判定" begin
    T=TddESCat
    image(value,applicable=T.proven)=(;value,applicable)
    read(values...;threshold=2)=T.evaluate_dimension(T.METER_DIMENSION,values;threshold)
    empty=read()
    @test empty.no_expression && !empty.complete && isnothing(empty.at_least)
    @test read(image(2),image(3)).at_least
    @test !read(image(0),image(1)).at_least
    @test isnothing(read(image(1),image(3)).at_least)
    @test isnothing(read(image(2),image(3)).expected)
    @test read(image(2),image(2)).expected==2
    @test read(image(3),image(1,T.disproven)).expected==3
    partial=read(image(3),image(4),image(1,T.unknown_truth),image(nothing))
    @test partial.unknown_guard && partial.missing_value && partial.conflict
    @test !partial.complete && isnothing(partial.at_least) && isnothing(partial.expected)
    @test partial.known_bounds==(3,4)
    @test T.evaluate_dimension(T.MOTION_DIMENSION,[2,-6],2,3)==(3,-9)
    @test isnothing(T.evaluate_dimension(T.MOTION_DIMENSION,[1,2],2,1))
    @test_throws ArgumentError T.evaluate_dimension(T.METER_DIMENSION,[1,2],2,1)
    @test_throws ArgumentError T.evaluate_dimension(T.MOTION_DIMENSION,[image(2)])
end

@testset "联合读数只在共享绑定上展开，缺读不会补全后继" begin
    T=TddESCat
    support=T.ColorCell[(2,2,3)]
    shape=T.shape_template(support)
    motion=T.EffectModel(:translation,shape,nothing,[1,0],T.ColorCell[],false)
    quantity=T.EffectModel(:count,shape,nothing,Int[],T.ColorCell[],false)
    rule=T.JointMechanism("expression",1,[motion,quantity],String[],"source",
        [(2,2)],[(0,0)],UInt8[0],nothing,nothing)
    frame=zeros(UInt8,5,5)
    frame[3,3]=3
    groups=T.public_components(frame)
    command=Dict("id"=>1)
    result=T.evaluate_joint_rule(rule,frame,groups,T.enclosure_pairs(groups),command)
    @test result.reason=="competing_measurement_successors"
    evidence=T.joint_dimension_evidence(rule,result,command;before_ref="input")
    @test evidence.gaps==["no_expression"]
    @test evidence.effects[1].expected==(1,0)
    @test evidence.effects[2].binding.before==1 && !evidence.effects[2].complete
    @test isempty(evidence.joint.rows) && !evidence.joint.complete
    @test T.semantic_hash(evidence)==T.semantic_hash(T.parse_json(T.canonical_bytes(evidence)))
    @test_throws ErrorException T.joint_dimension_evidence(rule,result,Dict("id"=>2);before_ref="input")

    # Use explicit scalar expressions, independent of any learned histories.
    function formula(program)
        expression=(;code=string(program.code),program.ports,guard=())
        raw=T.scalar_value(program,1)
        value=isnothing(raw) || raw<0 ? nothing : Int(raw)
        return (;expression,value,applicable=T.proven,reads=String[],definitions=String[])
    end
    images=NamedTuple[formula(T.ScalarProgram(0)),formula(T.ScalarProgram(T.scalar_constant(2)))]
    part=merge(result.fragments[2],(;images))
    reading=T.effect_dimension_evidence(2,quantity,part)
    @test reading.gaps==["value_conflict"] && reading.complete && isnothing(reading.expected)
    @test T.semantic_hash(reading)==T.semantic_hash(T.parse_json(T.canonical_bytes(reading)))
    parts=[result.fragments[1],part]
    joint=T.dimension_joint_rows([first(evidence.effects),reading],parts)
    @test joint.complete && [r.values for r in joint.rows]==[[(1,0),1],[(1,0),2]]
    other=merge(part,(instance="other",))
    unlinked=T.dimension_joint_rows([reading,reading],[part,other])
    @test !unlinked.complete && isempty(unlinked.rows) && unlinked.gap=="unlinked_successors"
    append!(images,formula.([T.ScalarProgram(0,("unbound",)),T.ScalarProgram(T.scalar_constant(-1))]))
    open=T.effect_dimension_evidence(2,quantity,part)
    @test Set(open.gaps)==Set(["value_conflict","missing_value","missing_operand","outside_domain"])
    @test !T.dimension_joint_rows([first(evidence.effects),open],parts).complete
end

@testset "计量绑定保留标定来源和允许的空间范围" begin
    T=TddESCat
    frame=zeros(UInt8,5,9)
    frame[2,2:6].=0x05
    meter=T.MeterBinding(T.MeterFace(T.Window(1,1,5,1),0x05,0x00,"source"),0x02,false,"scale")
    model=T.EffectModel(:measurement,T.ColorCell[],nothing,Int[],T.ColorCell[],false,meter)
    part=T.result_model(model,frame,T.public_components(frame),[],Dict("id"=>1);meters=[meter])
    effect=T.effect_dimension_evidence(1,model,part)
    @test effect.binding.instance==T.meter_identity(meter)
    @test effect.binding.before==effect.binding.capacity==5
    @test effect.binding.source.pattern==T.meter_pattern(meter)
    @test Set(effect.reads)==Set(["source","scale"])
    @test T.semantic_hash(effect)==T.semantic_hash(T.parse_json(T.canonical_bytes(effect)))
    @test T.effect_dimension_evidence(1,model,nothing).gaps==["missing_binding"]
end
