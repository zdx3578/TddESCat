module WindowFocus
using Test,TddESCat
const T=TddESCat
const N=T.NativeActionCategory
function gates(read)
    map(collect(Iterators.product(ntuple(i->(false,true),4)...))) do (free,uncommitted,starts,compatible)
        T.window_history_gate(free,uncommitted,starts) do
            read[]+=1
            compatible
        end
    end
end
function construction(i,present,enabled)
    q=["ordinary","second","last"]
    bank=(;queue=q,tasks=Dict(key=>(;front=(;catalog="new")) for key in q))
    key=present ? q[i] : "absent"
    request=Dict("id"=>"d","question"=>key,"window"=>"previous","catalog"=>enabled ? "new" : "old")
    ref=Ref{Any}()
    selected=T.window_construction_slice(bank,request,ref)
    (;selected,pending=bank.queue,feedback=ref[])
end
@testset "只在分歧上唤醒未决提问，按实际队列结算" begin
    read=Ref(0)
    baseline=gates(read)
    @test read[]==2
    ordinary=Dict("id"=>6,"x"=>5,"y"=>3)
    other=Dict("id"=>6,"x"=>3,"y"=>5)
    scalar=Dict("id"=>4)
    questions=[(eligible,a,b,prior) for eligible in (true,false) for a in (ordinary,other,scalar)
            for b in (ordinary,other,scalar) for prior in (true,false)]
    answers=[T.window_review(r...) for r in questions]
    trials=[(i,exists,enabled) for i in 1:3 for exists in (true,false) for enabled in (true,false)]
    schedules=[construction(row...) for row in trials]
    N.with_backend(N.contract()) do
        read[]=0
        @test gates(read)==baseline
        @test read[]==2
        for (row,expected) in zip(questions,answers)
            @test T.window_review(row...)==expected
        end
        @test T.window_review(true,ordinary,deepcopy(ordinary),false)==:same_action
        @test isnothing(T.window_review(true,ordinary,other,false))
        @test T.window_review(true,ordinary,other,true)==:previously_confirmed
        for (row,expected) in zip(trials,schedules)
            actual=construction(row...)
            @test actual==expected
            @test actual.feedback.candidates==["ordinary","second","last"]
            @test (actual.feedback.status=="construction_slice_reordered") ==
                (actual.selected!="ordinary" && first(actual.pending)=="ordinary")
        end
        @test_throws ArgumentError T.construction_slice(3,4,true)
    end
end
end
