# Re-use the issuing, authorizing, freezing, cold replay and settling
# operations of a normal FactorUses session. Export no Julia internals.
include(joinpath(@__DIR__,"..","julia","v22_factor_uses.jl"))
let F=FactorUseTests, T=FactorUseTests.T
    F.N.with_backend(F.N.contract()) do
        open(only(ARGS),"w") do stream
            function export_event(s,r,groups)
                s.record["step_review"]=(;factors=r.p.seal)
                before=[collect(row) for row in eachrow(last(s.a.observation.frames))]
                frame=[[collect(row) for row in eachrow(last(s.b.observation.frames))]]
                println(stream,T.JSON.json((;s.record,before,s.paid,data=(;frame),r.feedback,groups)))
            end
            F.composing_receipts(;observe=export_event)
        end
    end
end
