using Test,TddESCat

@testset "角色重现、撤证及认知恢复保留实际读取的独立见证" begin
    T=TddESCat
    before=zeros(UInt8,6,6)
    before[3,2:4].=1
    after=copy(before)
    after[3,3]=2
    template=T.shape_template(only(g for g in T.public_components(before) if first(g)[3]==1))
    members=[(1,0)]
    ref="partition-role/"*T.semantic_hash([template,members])
    occurrence(e)=(;template,members,witness=(;event=e,before_ref="pre-"*e,phase=0,side="split",point=(2,2)),
        reads=["pre-"*e,e])
    view(f)=T.EndpointView(f,T.public_components(f))
    memory=T.TransitionMemory()
    T.queue_supports!(memory,view(before),view(after),(0,1,"scope"),0,(0,0),"question","pre","context")
    for id in ["first","next","first"]
        T.sync_support_language!(memory,Dict(ref=>occurrence(id)))
    end
    @test length(memory.role_reopen)==2
    @test length(T.role_occurrences(memory.role_language[ref]))==2
    saved=T.parse_json(T.JSON.json(T.pack_cognition(memory)))
    function deliver(m)
        records=NamedTuple[]
        for i in 1:32
            isempty(m.role_reopen) && break
            T.expand_support_transitions!(m,1;reinterpretations=records)
        end
        @test isempty(m.role_reopen)
        for r in records
            @test only(r.reads)==(ref,T.semantic_hash(r.bindings[ref]))
            @test r.work==T.interpretation_work_id("question",r.kind,r.scope,r.reads)
        end
        return [r.bindings[ref].witness.event for r in records]
    end
    @test deliver(T.unpack_cognition(saved))==["first","next"]
    m=T.unpack_cognition(saved)
    T.track_reads!(m.dependencies,"uses-definition",[ref])
    T.invalidate_dependents!(m.dependencies,["first"])
    @test "uses-definition" ∉ m.dependencies.invalid
    @test deliver(m)==["next"]
    @test T.live_role_occurrence(m.role_language[ref],m.dependencies.invalid)==occurrence("next")
    T.invalidate_dependents!(m.dependencies,["next"])
    @test "uses-definition" in m.dependencies.invalid
    @test isnothing(T.live_role_occurrence(m.role_language[ref],m.dependencies.invalid))
    index=T.KnowledgeAccess()
    T.index_partition_access!(index,m.role_language)
    queried=T.access_bindings(index,"role",(object=[("parent",T.semantic_hash(template))],))
    @test length(queried.rows)==2 && length(unique(row["occurrence"] for row in queried.rows))==2
    T.invalidate_order_read!(index.orders,"first")
    @test length(T.access_bindings(index,"role",(object=[("parent",T.semantic_hash(template))],)).rows)==1
end
