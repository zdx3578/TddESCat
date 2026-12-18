using Test, TddESCat

@testset "跨域保序证明绑定两侧闭域和声明" begin
    T=TddESCat
    d=T.DimensionDefinition(:cells,:support,"pixel";comparison=:subset)
    left=T.order_value(d,"a",[1])
    right=T.order_value(d,"b",[2,3])
    rows=[1=>2,4=>3]
    make(a,b,labels=rows)=T.OrderMapping(a,b,labels;source="alignment")
    compare(a,b,m)=T.mapped_dimension_order(a,b,:default,m)
    m=make(left,right)
    result=compare(left,right,m)
    @test result.truth==T.proven && result.witness.source=="alignment"
    @test compare(right,left,T.reverse_order_mapping(m)).truth==T.disproven
    @test compare(right,left,m).reason==:stale_domain_map
    @test compare(left,T.order_value(d,"b",[2]),m).truth==T.unknown_truth
    @test compare(left,right,T.OrderMapping(left,right,rows)).truth==T.unknown_truth
    @test compare(left,right,make(left,right,[1=>2])).reason==:incomplete_domain_map
    for labels in ([1=>2,1=>3],[1=>2,4=>2],[1=>"2",4=>"3"],(true=>2,4=>3))
        @test compare(left,right,make(left,right,labels)).reason==:invalid_domain_map
    end
    @test T.mapped_dimension_order(left,right,:prefix,m).reason==:undeclared_comparison
    partial=T.order_value(d,"a",[1];possible=[1,4])
    @test compare(partial,right,make(partial,right)).reason==:open_bounds
    for other in (T.DimensionDefinition(:cells,:actor,"pixel";comparison=:subset),
                  T.DimensionDefinition(:cells,:support,"inch";comparison=:subset),
                  T.DimensionDefinition(:cells,:support,"pixel";comparison=:subset,version=2),
                  T.DimensionDefinition(:cells,:support,"pixel";comparison=:subset,clock=:frame),
                  T.DimensionDefinition(:cells,:support,"pixel";comparison=:subset,phase=:after),
                  T.DimensionDefinition(:cells,:support,"pixel";comparison=:subset,frame=:view),
                  T.DimensionDefinition(:cells,:support,"pixel";comparison=:subset,uses=(:recall,:plan)),
                  T.DimensionDefinition(:cells,:support,"pixel";comparison=:subset,program=["other"]))
        b=T.order_value(other,"b",[2,3])
        @test compare(left,b,make(left,b)).reason==:incompatible_definition
    end
    plan=T.DimensionDefinition(:cells,:support,"pixel";comparison=:subset,uses=(:plan,))
    a=T.order_value(plan,"a",[1])
    b=T.order_value(plan,"b",[2,3])
    @test T.dimension_order(a,b;mapping=make(a,b)).reason==:unsupported_use
    @test T.compare_dimension_scopes(a,b;mapping=make(a,b),use=:plan).relation==:strictly_finer
    a=T.order_value(:mechanism,"a",[(3,1,4)])
    b=T.order_value(:mechanism,"b",[(3,2,3)])
    @test T.dimension_order(a,b;mapping=make(a,b)).reason==:transition_subset
    @test T.simulation_order(a,a).reason==:undeclared_comparison
    a=T.order_value(:time,"a",[1,1])
    b=T.order_value(:time,"b",[2,3,2])
    @test compare(a,b,make(a,b)).truth==T.disproven
    @test T.mapped_dimension_order(a,b,:subsequence,make(a,b)).truth==T.proven
    partition=T.DimensionDefinition(:answers,:input,"class";comparison=:refines)
    a=T.order_value(partition,"a",[(1,1),(4,2)])
    b=T.order_value(partition,"b",[(2,true),(3,true)])
    @test compare(a,b,make(a,b)).truth==T.proven
    @test compare(b,a,T.reverse_order_mapping(make(a,b))).reason==:split_class
    i=("selected","contains",1,2,3)
    j=("other","contains",2,1,3)
    a=T.order_value(:object,"a",[i])
    b=T.order_value(:object,"b",[j])
    @test compare(a,b,make(a,b,[i=>j])).reason==:invalid_domain_map
end

@testset "有限作用模拟逐个检查可达状态和动作的全部后继" begin
    T=TddESCat
    d=T.DimensionDefinition(:machine,:transition,"visible";comparison=:simulates)
    edge(next;action="move",output=1)=(;action,output,next)
    state(id,edges...;observation=0,terminal=false,enabled=unique([e.action for e in edges]))=
        (;id,observation,terminal,enabled,transitions=collect(edges))
    machine(states...;domain="a",source="closed-machine",complete=true,initial=1)=
        T.simulation_value(d,domain,initial,collect(states);source,complete)
    sim=T.simulation_order
    loop=machine(state(1,edge(1)))
    cycle=machine(state(1,edge(2)),state(2,edge(1)))
    @test sim(loop,cycle).truth==sim(cycle,loop).truth==T.proven
    @test T.compare_dimension_scopes(loop,cycle).relation==:equivalent
    @test sim(loop,cycle;use=:verify).reason==:unsupported_use
    @test length(sim(loop,cycle).witness.relation)==2
    # The unchosen branch cannot invalidate a valid existential match.
    choice=machine(state(1,edge(2),edge(1)),state(2;terminal=true))
    @test sim(loop,choice).truth==T.proven
    @test sim(choice,loop).truth==T.disproven
    @test sim(loop,machine(state(1,edge(1)),state(2;terminal=true))).truth==T.proven
    @test sim(loop,machine(state(1,edge(1;action="wait")))).truth==T.disproven
    @test sim(loop,machine(state(1,edge(1;output=2)))).truth==T.disproven
    @test sim(loop,machine(state(1,edge(1;output="1")))).truth==T.unknown_truth
    @test sim(loop,machine(state(1,edge(1);observation=1))).truth==T.disproven
    # Same first-step output, but no valid continuation after two steps.
    stop=machine(state(1,edge(2)),state(2,edge(3)),state(3;terminal=true))
    failure=sim(loop,stop)
    @test failure.reason==:simulation_counterexample && length(failure.witness.failures)==3
    for incomplete in (machine(state(1,edge(2))),machine(state(1;enabled=["move"])),
                       machine(state(1,edge(1);enabled=[])),machine(state(1),state(1)),
                       machine(state(1);initial=2),machine(state(1);source=""),
                       machine(state(1);complete=false),T.order_value(d,"a",[(1,2,3)]))
        @test sim(loop,incomplete).truth==T.unknown_truth
    end
    foreign=machine(state(1,edge(1;output=6);observation=5);domain="b")
    @test sim(loop,foreign).reason==:missing_domain_map
    map=T.OrderMapping(loop,foreign,[0=>5,1=>6];source="output-alignment")
    @test T.mapped_dimension_order(loop,foreign,:simulates,map).truth==T.proven
    @test T.compare_dimension_scopes(loop,foreign;mapping=map).relation==:equivalent
    @test T.mapped_dimension_order(foreign,loop,:default,T.reverse_order_mapping(map)).truth==T.proven
    partial=T.OrderMapping(loop,foreign,[0=>5];source="incomplete")
    @test T.mapped_dimension_order(loop,foreign,:default,partial).reason==:incomplete_domain_map
end
