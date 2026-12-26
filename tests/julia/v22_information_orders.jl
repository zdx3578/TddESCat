module V22InformationOrders
using TddESCat, Test, Random
const T=TddESCat
const N=T.NativeActionCategory

@testset "独立交叉重排只在同一优先类内按历史、信息及原秩比较" begin
    rng=MersenneTwister(41023)
    N.with_backend(N.contract()) do
        for trial in 1:240
            rows=[(;action=Dict("id"=>i),
                rank=(rand(rng,1:3),rand(rng,Bool)),
                priority=(rand(rng,Bool),rand(rng,Bool),rand(rng,0:2)),
                unseen=rand(rng,Bool),
                information=rand(rng,(0.0,nextfloat(0.0),1.0,nextfloat(1.0),floatmax(Float64))))
                for i in 1:rand(rng,1:48)]
            for scored in (false,true),history_active in (false,true)
                order=(;rows,scored,history_active)
                winners=T.information_orders(order)
                @test winners==ntuple(i->T.relation_preference(order,iseven(i),i>2),4)
            end
        end
        rows=[(;action=i,rank=1,priority=(false,false,0),unseen=i>=3,
            information=iseven(i) ? nextfloat(1.0) : 1.0) for i in 1:6]
        @test T.information_orders((;rows,scored=true,history_active=true))==(1,2,3,4)
    end
end
end
