using Test, TddESCat

@testset "划分重写保持事件、输出和外部读取边" begin
    rewrite=TddESCat.partition_interface_rewrite
    for labels in ([2,1], [1,2,1,2], [3,1,2,3,1,3])
        snapshot=copy(labels)
        result=rewrite(labels)
        (;events,output,reader,classes,edges)=result
        @test labels==snapshot
        @test length(events)==length(labels)
        @test length(classes)==maximum(labels)
        @test allunique([events;output;reader;classes])
        @test issorted(edges) && length(edges)==length(labels)+length(classes)+1
        successors(v)=[y for (x,y) in edges if x==v]
        @test successors(output)==[reader] && isempty(successors(reader))
        @test all(v->successors(v)==[output],classes)
        @test all(i->successors(events[i])==[classes[labels[i]]],eachindex(events))
        @test rewrite(labels)==result
        graph=TddESCat.parse_json(TddESCat.JSON.json(result))
        @test TddESCat.verify_partition_interface(graph,labels)
        pop!(graph["edges"])
        @test_throws ErrorException TddESCat.verify_partition_interface(graph,labels)
    end
    for invalid in (Int[], [1], [1,1], [1,3], [0,1], [-1,1,2], [1,typemax(Int)])
        @test_throws ArgumentError rewrite(invalid)
    end
end

@testset "拒绝错接、合并或遗漏的接口" begin
    C=TddESCat.Catlab
    cat=TddESCat.SUPPORT_CATEGORY
    check=TddESCat.check_partition_pushout
    interface=C.Graph(2)
    same=C.ACSetTransformation(interface,interface;V=[1,2],cat)
    swapped=C.ACSetTransformation(interface,interface;V=[2,1],cat)
    merged=C.ACSetTransformation(interface,interface;V=[1,1],cat)
    unused=C.ACSetTransformation(interface,C.Graph(3);V=[1,2],cat)
    @test_throws ErrorException check(same,same,same,swapped)
    @test_throws ErrorException check(same,same,merged,merged)
    @test_throws ErrorException check(same,same,unused,unused)
end
