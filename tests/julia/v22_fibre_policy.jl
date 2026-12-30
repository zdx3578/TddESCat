module FibrePolicyTests
using Test, TddESCat
const T=TddESCat
const P=T.FibrePolicy
const SCOPE=("001","010")
const CMD=(1,-1,-1)
const SRC="root"
const CHILD="second"
const ANCHOR="segment"

function trace()
    task=(;events=["a"],groups=["a"],teaching=String[],dependencies=String[])
    previous=(;event="prior",policy_anchor=ANCHOR)
    h=(;sequence=10,previous,active=Dict("i"=>task),fibre=T.fibre_store())
    plan=(;before="prior",command=CMD,sequence=11)
    h,plan,T.DependencyIndex()
end
function call(source,n,answer;purpose=:reuse,scope=SCOPE)
    (;source,purpose,scope,id="i",member=n,answer,call="call$n")
end
function offer(h,plan,index,source=SRC)
    calls=[call(source,1,0),call(source,2,nothing),call(source,3,1)]
    raw=(;calls,source=SRC,reads=String[])
    P.attach(h,plan,raw,index.invalid)
end
function note!(h,index,seq,source,truth;event="e$seq",anchor=ANCHOR,cmd=CMD,purpose=:reuse)
    paid=NamedTuple[(;call="$event-$i",purpose,expect=0,actual=v,events=("x","y","z"))
                    for (i,v) in pairs(truth)]
    report=(;event,before="origin$seq",at=2seq+1,paid)
    saved=P.observe!(index,report,SCOPE,anchor,cmd,source)
    push!(get!(Vector{NamedTuple},h.fibre.batches,(SRC,SCOPE)),saved)
    saved
end

@testset "同一实收的多个位置只算一组，不用本次结果选本次回答" begin
    h,plan,index=trace()
    initial=offer(h,plan,index)
    @test initial.policy.selected==[1,nothing,1]
    @test only(initial.policy.profiles).reason===:new
    @test P.permission(index,initial)
    x=note!(h,index,1,SRC,[0,0])
    @test P.verify(index,x,SCOPE,SRC)
    @test_throws ErrorException P.verify(index,x,SCOPE,CHILD)
    @test_throws ErrorException P.verify(index,merge(x,(;event="wrong")),SCOPE,SRC)
    @test_throws ErrorException note!(h,index,1,SRC,[0,0])
    admitted=offer(h,plan,index)
    @test only(admitted.policy.profiles).good==1
    @test only(admitted.policy.profiles).correct==2
    @test only(admitted.policy.profiles).reason===:adopt
    @test admitted.policy.selected==[0,nothing,1]
    @test P.permission(index,admitted)
    @test initial.policy.selected[1]==1
    invalid=deepcopy(index)
    T.invalidate_dependents!(invalid,["e1"])
    @test x.review.id in invalid.invalid
    @test_throws ErrorException P.permission(invalid,admitted)
    @test only(offer(h,plan,invalid).policy.profiles).reason===:withdrawn
    bad=note!(h,index,2,SRC,[0,0,1])
    @test P.verify(index,bad,SCOPE,SRC)
    fallback=offer(h,plan,index,CHILD)
    @test only(fallback.policy.profiles).bad==1
    @test only(fallback.policy.profiles).reason===:failed
    @test fallback.policy.selected[1]==1
    note!(h,index,3,CHILD,[0])
    @test only(offer(h,plan,index,CHILD).policy.profiles).reason===:recover
    @test offer(h,plan,index,CHILD).policy.selected[1]==0
    @test only(offer(h,plan,index,"other").policy.profiles).reason===:failed
    @test only(offer(h,merge(plan,(;command=(2,-1,-1))),index,CHILD).policy.profiles).reason===:new
    @test only(offer(h,merge(plan,(;before="different")),index,CHILD).policy.profiles).reason===:new
    push!(h.active["i"].groups,"e3")
    @test only(offer(h,plan,index,CHILD).policy.profiles).reason===:failed
    push!(h.fibre.batches[(SRC,SCOPE)],bad)
    @test_throws ErrorException offer(h,plan,index,CHILD)
end

@testset "撤销、缺答、漏记、不同用途和两种净收益分母独立核算" begin
    h,plan,index=trace()
    note!(h,index,1,SRC,[0];purpose=:protection)
    note!(h,index,2,SRC,[0];anchor="other")
    @test only(offer(h,plan,index).policy.profiles).reason===:new
    note!(h,index,3,SRC,[1,1,1])
    note!(h,index,4,CHILD,[0,0,0])
    @test only(offer(h,plan,index,CHILD).policy.profiles).reason===:unproven
    note!(h,index,5,CHILD,[0])
    q=offer(h,plan,index,CHILD)
    @test only(q.policy.profiles).reason===:recover
    @test q.policy.selected==[0,nothing,1]
    result=NamedTuple[
        (;call="call1",answer=0,actual=0,status=:supported),
        (;call="call2",answer=nothing,actual=nothing,status=:open),
        (;call="call3",answer=1,actual=nothing,status=:unknown)]
    status=P.settle(q,result,true)
    @test status.correct==1 && status.unknown==1 && status.opened==1
    @test status.net_original==1 && status.net_generated==0
    @test_throws ErrorException P.settle(q,result,false)
    @test_throws ErrorException P.settle(q,result[1:2],true)
    @test_throws ErrorException P.settle(q,result[[1,3,2]],true)
    @test_throws ErrorException P.settle(q,[result[1],merge(result[2],(;actual=1)),result[3]],true)
    fake=deepcopy(q)
    fake.policy.selected[2]=1
    @test_throws ErrorException P.permission(index,fake)
    push!(q.policy.selected,0)
    @test_throws ErrorException P.permission(index,q)
    note!(h,index,11,CHILD,[0])
    @test_throws ErrorException offer(h,plan,index,CHILD)
end

@testset "已启用会话不能删除整份采用计划，旧版输出保持原样" begin
    p=zeros(UInt8,2,4)
    k=T.OnlineKnowledge()
    r=Dict{String,Any}("step_review_version"=>1)
    old=T.freeze_generated_methods(k,p,"a",CMD,1;version=8)
    q=T.freeze_generated_methods(k,p,"a",CMD,1;version=8,decision_record=r)
    @test !haskey(old.fibre,:policy) && haskey(q.fibre,:policy)
    @test isempty(q.fibre.policy.slots)
    @test T.check_method_permission(k.dependencies,q,"a",CMD)
    @test_throws ErrorException P.enabled(Dict("step_review_version"=>true))
    @test_throws ErrorException T.settle_generated_methods!(deepcopy(k),old,p,p,"b","b";decision_record=r)
    @test_throws ErrorException T.settle_generated_methods!(deepcopy(k),q,p,p,"b","b")
    raw=Base.structdiff(q,(;q.seal))
    modified=merge(raw,(;fibre=merge(raw.fibre,(;policy=merge(raw.fibre.policy,(;anchor="f"))))))
    fake=merge(modified,(;seal=T.response_digest(modified)))
    @test_throws ErrorException T.settle_generated_methods!(deepcopy(k),fake,p,p,"b","b";decision_record=r)
    paid=T.settle_generated_methods!(k,q,p,p,"b","b";decision_record=r)
    @test paid.fibre.policy.opportunities==0
    @test T.verify_revision_tasks(k)
    @test_throws ErrorException T.settle_generated_methods!(k,q,p,p,"b","b";decision_record=r)
    recovered=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
    @test T.verify_revision_tasks(recovered)
    q2=T.freeze_generated_methods(recovered,p,"b",CMD,2;version=8,decision_record=r)
    @test q2.fibre.policy.anchor=="a"
end
end
