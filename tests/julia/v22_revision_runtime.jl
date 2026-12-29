function run_revision_path()
    k=T.OnlineKnowledge()
    frame=zeros(UInt8,4,8)
    seq=0
    trace=NamedTuple[]
    function tick(cmd=1,changes=();boundary=:continuous)
        seq+=1
        prev="evt-$(seq-1)"
        now="evt-$seq"
        command=(cmd,-1,-1)
        frozen=T.freeze_generated_methods(k,frame,prev,command,seq)
        @test T.check_method_permission(k.dependencies,frozen,prev,command)
        altered=merge(frozen,(;command=(2,1,4)))
        @test_throws ErrorException T.check_method_permission(k.dependencies,altered,prev,command)
        after=copy(frame)
        for (x,y,value) in changes
            after[y+1,x+1]=value
        end
        receipt=T.settle_generated_methods!(k,frozen,frame,after,now,now;boundary)
        @test receipt.event==now && receipt.seal==frozen.seal
        push!(trace,(;frozen,receipt))
        frame=after
        receipt
    end
    tick()
    @test !isempty(tick(2,[(0,0,1)]).repairs)
    tick(1,[(0,0,0)])
    @test !isempty(tick().uses)
    tick();tick()
    tick(2,[(3,0,1)])
    tick(1,[(3,0,0)])
    proof=tick()
    @test !isempty(proof.publications)
    @test length(T.revision_publications(k))>=1
    tick()
    tick()
    tick(1,[(7,3,1)])
    fresh=tick(1,[(7,2,1)])
    @test any(x->!isnothing(x.method),fresh.repairs)
    @test all(x->x.origin!=:generated || !isnothing(x.method),fresh.repairs)
    tick(1,[(7,3,0),(7,2,0)])
    check=tick()
    @test any(x->x.status==:supported && x.unseen,check.uses)
    contradict=tick(2,[(7,2,1)])
    @test any(x->x.status==:refuted && !isnothing(x.method),contradict.uses)
    @test any(r->r.origin==:correction && !isnothing(r.failure),contradict.repairs)
    @test !isempty(contradict.withdrawn)
    roundtrip=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
    @test T.verify_revision_tasks(roundtrip)
    peek(q)=T.freeze_generated_methods(q,frame,"evt-$seq",(2,-1,-1),seq+1)
    @test peek(k)==peek(roundtrip)
    tampered=deepcopy(roundtrip)
    active=first(values(T.revision_history(tampered).active))
    active.rows[1][1]+=123
    @test_throws ErrorException T.verify_revision_tasks(tampered)
    @test_throws ErrorException T.settle_generated_methods!(k,last(trace).frozen,frame,frame,
        "evt-$seq","evt-$seq";boundary=:continuous)
    clear=tick(7;boundary=:isolated)
    @test isempty(clear.repairs) && all(x->x.status==:unknown,clear.uses)
    @test isempty(last(trace).frozen.calls)
    @test isempty(tick().uses)
    @test isempty(tick().repairs)
    trace
end
@testset "事前实际生成、独立结算、未见端口、反例、检查点和跨界" begin
    a=run_revision_path()
    N.with_backend(N.contract()) do
        b=run_revision_path()
        @test a==b
    end
end

@testset "缺失确认组不作独立结算，也不撤掉未证伪的读法" begin
    k=T.OnlineKnowledge()
    a=fill(UInt8(1),1,3)
    b=copy(a)
    b[2]=0
    function review(i,before,after,group,action)
        plan=T.freeze_generated_methods(k,before,string(i-1),(action,-1,-1),i)
        T.settle_generated_methods!(k,plan,before,after,string(i),group)
    end
    review(1,a,a,"one",1)
    review(2,a,b,"two",2)
    review(3,b,a,nothing,1)
    p=review(4,a,a,"one",1)
    @test !isempty(p.uses) && all(x->x.status===:unknown,p.uses)
    @test !isempty(review(5,a,a,"other",1).uses)
    @test isempty(T.revision_publications(k))
end
