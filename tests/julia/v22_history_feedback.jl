module HistoryFeedback
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory
@testset "历史票据、未结义务、偏离与失效不互借信用" begin
    bits=(false,true)
    status=[(a,b,c,d,boundary) for a in bits for b in bits for c in bits for d in bits
        for boundary in (nothing,"win","public_reset","isolated_action","level_advance","game_over")]
    passive=[(a,b,c,d,e) for a in bits for b in bits for c in bits for d in bits for e in bits]
    points=[(p,"x",d,isnothing(d) ? nothing : get(d,"x",nothing))
        for p in (nothing,Dict("output"=>"x"),Dict("output"=>"y"))
        for d in (nothing,Dict{String,Float64}(),Dict("x"=>0.),Dict("x"=>0.002))]
    edges=[(Dict("a"=>1,"b"=>2),s,c)
        for s in (nothing,(;obligations=["a","c"]),(;obligations=["b"]))
        for c in (Dict(),Dict("a"=>(;distribution=3)),Dict("c"=>(;distribution=4)))]
    frozen=[T.history_progress(x...) for x in status]
    observed=T.history_test_results(passive)
    forecast=[T.history_feedback_verdict(x...) for x in points]
    available=[T.history_edge_selection(x...) for x in edges]
    N.with_backend(N.contract()) do
        for (a,b) in zip(status,frozen)
            @test T.history_progress(a...)==b
        end
        @test T.history_test_results(passive)==observed
        for (a,b) in zip(points,forecast)
            @test T.history_feedback_verdict(a...)==b
        end
        for (a,b) in zip(edges,available)
            @test T.history_edge_selection(a...)==b
        end
        select=Dict("ticket"=>"t","question"=>"q")
        protocol=Dict{String,Any}("receipts"=>[],"status"=>"continuation","steps"=>[["1:-1:-1"],["2:-1:-1"]],
            "question"=>"q","ticket"=>"t","start"=>"root")
        event=Dict("command_ref"=>"a","event_id"=>"e","before_ref"=>"root","action"=>Dict("id"=>1))
        live=T.advance_history_protocol(protocol,event,"a",nothing,select,"first")
        @test live["status"]=="continuation"
        @test T.advance_history_protocol(live,event,"a",nothing,select,"first")===live
        @test_throws ErrorException T.advance_history_protocol(protocol,event,"a",nothing,
            Dict("ticket"=>"t","question"=>"else"),"first")
        next=merge(event,Dict("command_ref"=>"b","event_id"=>"f","before_ref"=>"e","action"=>Dict("id"=>2)))
        done=T.advance_history_protocol(live,next,"b","win",select,"second")
        @test done["status"]=="completed"
        @test T.advance_history_protocol(live,next,nothing,"isolated_action",nothing,nothing)["status"]=="terminated"
        @test T.advance_history_protocol(live,next,"b",nothing,nothing,"second")["status"]=="deviated"
    end
end
end
