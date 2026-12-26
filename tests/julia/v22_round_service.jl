module NativeRoundEligibility
using TddESCat,Random,Test
const T=TddESCat
const N=T.NativeActionCategory

function draft(i,k)
    p=(;question="q$i",source=:base,reason="",control=false,subject=())
    k==1 && return merge(p,(source=:relation,reason="test_context_transfer",subject=((revision_review=true,),)))
    k==2 && return merge(p,(source=:repeat_confirmation,))
    k==3 && return merge(p,(control=true,root_consequence=(guaranteed=3,)))
    k==4 && return merge(p,(receipt_goal=true,))
    k==5 && return merge(p,(goal_continuation=true,))
    k==6 && return merge(p,(visual_continuation=true,))
    k==7 && return merge(p,(common_probe=true,))
    k==8 && return merge(p,(endpoint_repetition=true,))
    k in (9,10) && return merge(p,(source=:operational,operational_probe=(priority=(k==9 ? 1 : 0,),)))
    if k in (11,12)
        phase=k==11 ? :restore_input : :validate_return
        return merge(p,(spatial_service=(origin=(motion_experiment=(;phase),),),))
    end
    if k in (13,14)
        h=(ticket="id",continuation=k==13,window=2)
        return merge(p,(source=:relation,reason="test_history_response",subject=(1,2,3,4,(history=h,))))
    end
    p
end

function trial(rng,no)
    batch=NamedTuple[draft(0,0)]
    for i in 1:rand(rng,1:35)
        p=draft(i,rand(rng,0:14))
        push!(batch,p)
        if rand(rng,1:3)==1
            push!(batch,p)
        end
    end
    service=T.ServiceRound()
    if no%3!=0
        push!(service.remaining,"q0")
        union!(service.remaining,(p.question for p in batch if rand(rng,Bool)))
    end
    for p in batch
        rand(rng,1:10)==1 && (service.blocked[p.question]=(;))
        rand(rng,Bool) && (service.pending[p.question]=(source=:relation,reason=:awaiting_next_input))
    end
    ends=Set(p.question for p in batch if rand(rng,1:12)==1)
    return (batch,service,ends,rand(rng,Bool),rand(rng,1:9),nothing,nothing)
end

function cover(rng)
    count=rand(rng,1:24)
    leaders=collect(1:2:2count)
    duties=sort!(["$(rand(rng,0:4)):d$i" for i in 1:rand(rng,1:20)])
    deferred=Set(d for d in duties if first(d)=='3' && rand(rng,Bool))
    missing=[BitSet(k for k in eachindex(duties) if rand(rng,Bool)) for _ in leaders]
    count>2 && (missing[3]=missing[2])
    return (;leaders,duties,deferred,missing)
end

function reference(c,joint)
    (;leaders,duties,deferred,missing)=c
    feasible=findall(isempty,missing)
    good=!isempty(feasible)
    conflict=good ? nothing : T.minimal_distinction_cover(missing;sources=leaders)
    if !good && joint
        function loss(row)
            values=zeros(Int,6)
            for i in row
                tier=Int(first(duties[i])-'0')
                values[tier==4 ? 6 : tier+1]+=1
                tier==3 && duties[i] ∉ deferred && (values[5]+=1)
            end
            return Tuple(values)
        end
        vals=loss.(missing)
        best=minimum(vals)
        return (;duties,eligible=leaders[findall(==(best),vals)],conflict,unserved_by_priority=best)
    elseif !good
        feasible=collect(eachindex(leaders))
        for i in eachindex(duties)
            rest=filter(j->i ∉ missing[j],feasible)
            isempty(rest) || (feasible=rest)
        end
    end
    return (;duties,eligible=leaders[feasible],conflict)
end

rng=MersenneTwister(220035)
cases=[trial(rng,i) for i in 1:160]
frozen=[T.service_domain(args...) for args in cases]
N.with_backend(N.contract()) do
    @testset "历史分支、保护恢复与重复义务" begin
        for (args,expected) in zip(cases,frozen)
            actual=T.service_domain(args...)
            for field in (:round_ready,:fresh,:committed_control,:history_starts,:history_continuations,
                          :branch_continuations,:visual_continuations)
                @test actual[field]==expected[field]
            end
        end
        for _ in 1:120
            c=cover(rng)
            for joint in (true,false)
                actual=T.native_duties(N.CHANNEL[],c.leaders,c.missing,c.duties,joint,c.deferred)
                @test actual==reference(c,joint)
            end
        end
    end
end
end
