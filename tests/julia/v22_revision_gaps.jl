@testset "已有读数全同后才保留缺口，下次事前用旧原件唤醒，第三次收款" begin
    function delayed(;same=false,version=2,breakpoint=false,revoke=false,inflight=false)
        k=T.OnlineKnowledge()
        a=episode("anonymous-a",1)
        b=episode("anonymous-b",6;op=1)
        root=T.publish_revision!(k,a,b)
        command=(1,-1,-1)
        f=zeros(UInt8,1,5)
        seq=20
        function tick(next;boundary=:continuous)
            before="g$(seq-1)"
            event="g$seq"
            plan=T.freeze_generated_methods(k,f,before,command,seq;version)
            @test T.check_method_permission(k.dependencies,plan,before,command)
            inflight && seq==22 && T.invalidate_dependents!(k.dependencies,["g20"])
            result=T.settle_generated_methods!(k,plan,f,next,event,event;boundary)
            f=next
            seq+=1
            plan,result
        end
        a=copy(f)
        b=copy(f)
        same || (b[1,5]=2)
        c=copy(b)
        c[1,1]=1
        tick(b)
        issue,miss=tick(c)
        @test isempty(miss.repairs) && only(miss.conflicts).members==[1]
        if version==1
            @test !haskey(issue,:wakes) && !haskey(miss,:obstructions)
            return
        end
        @test isempty(issue.wakes) && length(miss.obstructions)==1
        open=only(miss.obstructions)
        @test open.members==[1] && open.events==["g20","g21"]
        @test open.status===:waiting
        k=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
        @test T.verify_revision_tasks(k)
        broken=deepcopy(k)
        T.revision_history(broken).snapshots["g21"].frame[1,1]=7
        @test_throws ErrorException T.verify_revision_tasks(broken)
        if revoke
            saved=T.freeze_generated_methods(k,f,"g21",command,22)
            T.invalidate_dependents!(k.dependencies,["g20"])
            @test_throws ErrorException T.check_method_permission(k.dependencies,saved,"g21",command)
            disabled,closed=tick(a)
            @test isempty(disabled.wakes) && only(closed.reopened).status===:withdrawn
            return
        end
        planned,paid=tick(a;boundary=breakpoint ? :terminal : :continuous)
        wake=only(planned.wakes)
        @test wake.id==open.id && !("g22" in planned.reads)
        @test isempty(planned.calls)
        if inflight
            @test isempty(paid.repairs) && only(paid.reopened).status===:withdrawn
        elseif breakpoint
            @test isempty(paid.repairs) && only(paid.reopened).status===:discontinuity
        elseif same
            @test wake.status===:indistinguishable && only(paid.reopened).status===:indistinguishable
            @test isempty(paid.repairs)
        else
            @test wake.positions==[5] && wake.projection==[[0],[2]]
            made=only(r for r in paid.repairs if get(r,:sensors,Int[])==[5])
            @test made.ports==[7] && made.method==root.id && made.events==["g20","g21"]
            @test only(paid.reopened).reader==made.id
            @test isempty(paid.uses)
            challenge,settled=tick(a)
            @test any(c->c.id==made.id && c.inputs==[0,0],challenge.calls)
            @test any(c->c.id==made.id && c.status===:supported && c.new_role,settled.uses)
            @test T.verify_revision_tasks(T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k)))))
        end
        @test isempty(T.revision_history(k).gaps)
    end
    delayed()
    delayed(;same=true)
    delayed(;version=1)
    delayed(;breakpoint=true)
    delayed(;revoke=true)
    delayed(;inflight=true)
    N.with_backend(N.contract()) do
        delayed()
    end
end

@testset "一个新端口不能承担两份区别时按证据联合" begin
    r=(;rows=[[1,1],[1,1],[1,1]],target=[0,0,1],ports=Int[])
    frames=[UInt8[0 1 1],UInt8[1 0 1],UInt8[1 1 1]]
    @test T.distinguishing_sites(r,frames)==[1,2]
    frames[3][1,3]=0
    @test T.distinguishing_sites(r,frames)==[3]
    frames[2]=copy(frames[3])
    @test isempty(T.distinguishing_sites(r,frames))
end
