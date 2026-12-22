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

@testset "保留实测输出、角色及撤去整份来源的不同影响" begin
    T=TddESCat
    samples=[(;event,command=Dict("id"=>1),previous_action=0,rows=[(2,3)],interface_rows=[(slot=1,role=i,)],
        expected=(i%2,),numeric_scope=nothing) for (i,event) in enumerate(["a","b","a","d"])]
    memberships=[1,2,1,2]
    residuals=[(2,),(-1,),(2,),(-1,)]
    cases=[(residual=(2,),),(residual=(-1,),)]
    reader=T.partition_reader_proof(memberships,samples,residuals,cases)
    @test reader.classes[1].sources==["a"] && reader.classes[2].sources==["b","d"]
    @test reader.after_withdrawal==[0,1,0,1] && !reader.control
    @test reader.rows[1].input!=reader.rows[3].input
    @test_throws ErrorException T.partition_reader_proof(memberships,samples,reverse(residuals),cases)
    @test_throws ErrorException T.partition_reader_proof(memberships,samples[1:2],residuals,cases)
    if haskey(ENV,"TDDE_PARTITION_READERS")
        rewrite=(;version=2,graph=T.partition_interface_rewrite(memberships),reader)
        T.atomic_json(ENV["TDDE_PARTITION_READERS"],(;rewrite,samples,memberships,residuals))
    end
end
