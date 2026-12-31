module CompositionChecks
using TddESCat, Test
const T=TddESCat
const D=T.GeneratedReads
const M=T.MotionRevisions
const N=T.NativeActionCategory
const c=(1,-1,-1)
function frame(t)
    a=zeros(UInt8,14,16)
    a[5:6,t+2:t+3].=iseven(t) ? [1 2] : [2 1]
    a[1,1:div(2t,3)].=3
    a
end

N.with_backend(N.contract()) do
    @testset "只读四次前缀，完整合成并分开结算" begin
        d=D.History()
        D.begin!(d,"a",frame(0))
        groups=Dict{String,String}()
        issue(invalid=Set{String}();kwargs...)=M.plan(d,[c],groups,invalid;kwargs...)
        for t in 1:4
            D.advance!(d,T.AdjacentEffects.action_frame_diff(string(t),d.before,c,d.frame,[frame(t)]))
            t==3 && @test isnothing(M.commitment(issue(),c))
        end
        plan=issue()
        sealed=M.commitment(plan,c)
        @test sealed.sources==string.(1:4)
        @test sealed.binding=="d1459459408bbe89d279fafec69caefeeca5dc8cc82933fb5b905c6846256b3a"
        @test sealed.forecast==[(0,2,0,0,3),(0,5,4,1,0),(0,7,4,0,1),(0,5,5,1,0),(0,7,5,0,1)]
        claim(p)=only(x.composition for r in p.models for x in r.predictions if hasproperty(x,:composition))
        img=claim(plan)
        @test img.stage==img.status=="defined" && length(img.refs)==4
        @test img.corrected.claimed==[70,71,72,86,87,88]
        @test isempty(intersect(first.(img.external.writes),img.corrected.claimed))
        @test isnothing(M.join_terminal(d.frame,merge(img.corrected,(;claimed=[3])),img.external,String[]))
        @test M.reissue(plan,d,[c],groups,String[])
        # Revoking a discovery invalidates its path. A different event
        # independently satisfies the member equation and can replace it.
        for k in (img.refs[1],"1")
            fresh=M.commitment(issue(Set([k])),c)
            @test fresh.sources==string.(2:4) && fresh.binding!=sealed.binding
            @test k ∉ only(fresh.witnesses).refs
        end
        for k in [img.refs[2:end]; img.ref; img.id; "2"]
            @test isnothing(M.commitment(issue(Set([k])),c))
        end
        for mode in ("no_discovery","no_failure","no_retention")
            @test isnothing(M.commitment(issue(;mode),c))
        end
        @test isnothing(M.commitment(issue(;clock="removed"),c))
        @test isnothing(M.commitment(plan,(2,-1,-1)))
        function score(a)
            only(x.composition for x in M.measure(plan,c,d.frame,[a]).details if hasproperty(x,:composition))
        end
        ok=score(frame(5))
        @test ok.complete && ok.corrected.local_match && ok.outside.correct
        @test !ok.corrected.complete && !ok.old_joined && !ok.baseline.local_match
        bad=frame(5)
        bad[1,3]=0
        changed=score(bad)
        @test changed.corrected.local_match && !changed.outside.correct && !changed.complete
        bad=frame(5)
        bad[5:6,7:8].=[1 2]
        changed=score(bad)
        @test !changed.corrected.local_match && changed.outside.correct && !changed.complete
        bad=frame(5)
        bad[5,6]=4
        @test score(bad).corrected.holes==[70]
        @test !score(frame(4)).corrected.local_match
        @test_throws ErrorException M.score_image(img,frame(3),frame(5))
        altered=deepcopy(plan)
        pop!(claim(altered).forecast)
        @test_throws ErrorException M.reissue(altered,d,[c],groups,String[])
        @test_throws ErrorException M.score_image(claim(altered),frame(4),frame(5))
        diagnose(a)=only(M.image_diagnosis(sealed,frame(4),a).paths)
        @test diagnose(frame(5)).matches==(;baseline=false,local_only=false,old_joined=false,complete=true)
        @test isempty(diagnose(frame(5)).needs)
        @test diagnose(bad).needs==["fill"]
        @test diagnose(bad).vacant==[70]
        bad=frame(5)
        bad[1,3]=0
        @test diagnose(bad).needs==["external"]
        @test diagnose(bad).repairs==[["external"]]
        bad[5:6,7:8].=[1 2]
        @test diagnose(bad).needs==["palette","external"]
        @test diagnose(bad).repairs==[["conditional","external"]]
        bad[1,3]=3
        @test diagnose(bad).needs==["palette"]
        @test diagnose(bad).repairs==[["conditional"]]
        @test M.repairs((;complete=false,old_joined=true,local_only=true,baseline=true))==[["conditional"],["external"]]
        stopped=frame(4)
        stopped[1,3]=3
        loss=diagnose(stopped)
        @test loss.needs==["movement"] && isempty(loss.vacant) && !isempty(loss.occluded)
        @test isnothing(loss.paint) && isempty(loss.other)
        partial=frame(5)
        partial[5,7]=0
        @test diagnose(partial).needs==["support"]
        corrupt=deepcopy(sealed)
        pop!(only(corrupt.witnesses).decomposition.claimed)
        @test_throws ErrorException M.image_diagnosis(corrupt,frame(4),frame(5))
        @test_throws ErrorException M.image_diagnosis(sealed,frame(3),frame(5))
        @test M.commitment(issue(),c)==sealed
    end
end
end
