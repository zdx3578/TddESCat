# The second teaching pair has equal requested outputs, different
# pre-colours and no terminal obstruction. The third problem is invisible
# in the last frame. It can only be judged from the full ordered receipt.
function clients()
    k=T.OnlineKnowledge()
    frame=zeros(UInt8,2,4)
    seq=0
    trace=NamedTuple[]
    function tick(a=1;cache=false,hold=false,v=nothing,pulse=false,other=false)
        seq+=1
        issue=Dict{String,Any}()
        before="i$(seq-1)"
        ref="i$seq"
        cmd=(a,-1,-1)
        got=route=nothing
        next=copy(frame)
        if !isnothing(v)
            next[1,(cache || other) ? 2 : 1]=v
        end
        steps=[next]
        if pulse
            peak=copy(next)
            peak[2,4]=1
            pushfirst!(steps,peak)
        end
        if cache
            source="input-$seq"
            r=(;id=source,prior=Int(frame[1,2]),value=1,status="known",causes=[source],sites=[2])
            issue["generated_reads"]=(;before,command=cmd,rows=[r])
            seen=(;id=source,expected=1,actual=Int(next[1,2]),members=[(1,0)],phase=0,
                status=next[1,2]==1 ? "supported" : "refuted")
            got=(;event=ref,status="settled",uses=[seen])
        end
        if hold
            offer=(;kind="prepare",plan=(;holds=[(3,1,0)]))
            issue["generated_route"]=(;before,selected=cmd,served=true,offer,predictions=NamedTuple[])
            route=(;event=ref,boundary="continuous",selected=cmd,damage=pulse ? [(1,3,1,0,1)] : NTuple{5,Int}[])
        end
        plan=T.freeze_generated_methods(k,frame,before,cmd,seq;decision_record=issue)
        @test T.check_method_permission(k.dependencies,plan,before,cmd)
        out=T.settle_generated_methods!(k,plan,frame,next,ref,ref;frames=steps,decision_record=issue,
            generated_reads=got,generated_route=route)
        push!(trace,(;plan,out))
        frame=next
        out
    end
    tick();tick(2;v=1);tick(1;v=0);tick()
    tick(2;v=1,other=true)
    tick(1;v=0,cache=true)
    conflict=tick(2;v=1,cache=true)
    @test any(r->r.purpose===:reuse,conflict.repairs)
    learned=tick(1;v=0,cache=true)
    @test any(x->x.status===:published,learned.publications)
    tick()
    tick(1;hold=true)
    moved=tick(2;hold=true,pulse=true)
    @test any(x->x.origin===:generated && x.purpose===:protection && x.new_role,moved.repairs)
    later=tick(2;hold=true,pulse=true)
    @test any(x->x.status===:supported && x.purpose===:protection && x.actual==0 &&
        x.expected==0 && x.new_role && x.cross_purpose,later.uses)
    @test T.verify_revision_tasks(T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k)))))
    reader=only(x.id for x in later.uses if x.purpose===:protection && x.new_role)
    for edit in ((;teaching=String[]),(;cross_purpose=false),(;generation=100))
        broken=deepcopy(k)
        active=T.revision_history(broken).active
        active[reader]=merge(active[reader],edit)
        @test_throws ErrorException T.verify_revision_tasks(broken)
    end
    missed=tick(2)
    @test all(x->x.purpose!==:protection,missed.uses)
    @test T.verify_revision_tasks(T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k)))))
    trace
end
@testset "终值与复用的独立失败共同产生全程保护程序" begin
    ordinary=clients()
    N.with_backend(N.contract()) do
        @test clients()==ordinary
    end
end
