module NativeServiceTests
using Test,TddESCat, Random
const T=TddESCat
const N=T.NativeActionCategory

function proposal(rng,i)
    a=rand(rng,1:7)
    action=a==6 ? T.click_action((rand(rng,0:2),rand(rng,0:2))) : Dict("id"=>a)
    q="q$(rand(rng,1:9))"
    m=rand(rng,(-Inf,-3.75,-0.0,0.0,0.25,1.5,1.5,7.0,Inf))
    name=rand(rng,(:base,:program,:relation,:public_goal,:frontier))
    item=(;question=q,action,source=name,reason="purpose$(rand(rng,1:3))",
        comparison_scope="s$(rand(rng,1:7))",unit=:nats,information=m,occurrence=i)
    if name==:program
        numeric=rand(rng,Bool)
        item=merge(item,(;reason=numeric ? "test_program_numeric_step" : item.reason,
            planning_service=(;repair=rand(rng,Bool),step=rand(rng,1:4),forecast_length=rand(rng,0:5))))
    elseif name==:public_goal
        item=merge(item,(;planning_service=(;linked=rand(rng,Bool),binding=rand(rng,Bool))))
    elseif name==:relation
        item=merge(item,(;scientific_question="a$(rand(rng,1:4))"))
    end
    rand(rng,1:11)==1 && (item=merge(item,(;receipt_goal=true)))
    rand(rng,1:7)==1 && (item=merge(item,(;operational_vote="v$(rand(rng,1:4))")))
    item
end

function review()
    rng=MersenneTwister(20261227)
    w=N.CHANNEL[]
    @testset "GAP 实际轮转、规划服务、计票与精确排序" begin
        @test_throws ErrorException T.merit_word(NaN)
        for round in 0:119
            offers=NamedTuple[proposal(rng,i) for i in 1:rand(rng,1:59)]
            round%3==0 && append!(offers,offers[1:min(3,end)])
            grouped=T.command_groups(offers)
            ready=Set(p.question for p in offers if rand(rng,Bool))
            priority=Set(p.question for p in offers if rand(rng,Bool))
            active=rand(rng,Bool,length(offers))
            active[1]=true
            domain=offers[active]
            version=round%2
            compatible=round%4<2
            inputs=(;compatible,scope_rotation_version=version)
            expected=T.frozen_domain(domain,p->true,grouped,priority,ready,round,inputs)
            answer=T.native_domain(w,domain,grouped,priority,ready,version,round,compatible)
            for tag in (:scope,:scopes,:leaders,:counts,:keys_in_order)
                @test isequal(answer[tag],expected[tag])
            end
            for (command,leader) in answer.leaders
                @test isequal(answer.plans[command],T.planning_service(grouped[command],leader,ready))
            end
            keys=answer.keys_in_order
            for scores in ([rand(rng,(-Inf,-0.0,0.0,0.5,0.5,Inf)) for _ in keys],
                           [rand(rng,-3:2)//rand(rng,1:5) for _ in keys],
                           [rand(rng,-2:1) for _ in keys])
                truth=T.frozen_service_order(keys,scores,answer.counts)
                out=T.native_service_order(w,keys,scores,answer.counts)
                @test out.order==truth
                @test out.ties==[i for i in truth if isequal(scores[i],scores[first(truth)]) &&
                    answer.counts[keys[i]]==answer.counts[keys[first(truth)]]]
            end
        end
        many=NamedTuple[(;action=T.click_action((i%64,i÷64)),source=:base,reason="sample",
            unit=:public_coverage,comparison_scope="public",question="fresh$i") for i in 0:511]
        grouped=T.command_groups(many)
        labels=Set(p.question for p in many)
        reply=T.native_domain(w,many,grouped,labels,labels,1,2,true)
        @test length(reply.plans)==512 && reply.diagrams==1 && all(==(1),values(reply.counts))
        @test w.kernel.sequence==602
    end
end
N.with_backend(review,N.contract())
end
