module MotionPrefixTests
using Test, TddESCat
const T=TddESCat
const D=T.GeneratedReads
const M=T.MotionRevisions
const N=T.NativeActionCategory
const ARCH=joinpath(@__DIR__,"../../docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence/third")

function replay(f,game,stop)
    d=D.History()
    path=only(filter(p->startswith(p,game) && endswith(p,".jsonl.gz"),readdir(ARCH)))
    io=T.CodecZlib.GzipDecompressorStream(open(joinpath(ARCH,path)))
    i=0
    try
        while !eof(io)
            line=T.parse_json(readline(io))
            line["kind"]=="window" && continue
            reset=line["kind"]=="reset"
            i+=!reset
            cmd=reset ? (0,-1,-1) : Tuple(Int.(line["value"]["action"]))
            plan=reset || first(cmd)==7 ? nothing : M.plan(d,[cmd],Dict(),Set{String}())
            ref=reset ? "$i/reset" : string(i)
            receipt=T.parse_json(readline(io))
            settled=T.parse_json(readline(io))
            @assert line["number"]==i==receipt["number"]==settled["number"]
            frames=Matrix{UInt8}[permutedims(reduce(hcat,UInt8.(r) for r in x)) for x in receipt["value"]["frame"]]
            if !reset && settled["value"]["continuous"]
                f(i,d,cmd,plan,frames)
                D.advance!(d,T.AdjacentEffects.action_frame_diff(ref,d.before,cmd,d.frame,frames))
            else
                D.begin!(d,ref,last(frames))
            end
            i>=stop && break
        end
    finally
        close(io)
    end
    @test i==stop
end

function cases()
    @testset "反例、位置反证、跨动作停留与位移误差分开结算" begin
        replay("ls20",44) do i,d,c,p,frames
            i in (6,7,9,43,44) || return
            r=only(p.models)
            prediction=only(r.predictions)
            detail=only(M.measure(p,c,d.frame,frames).details)
            @test !p.control && isnothing(p.trial)
            @test M.reissue(p,d,[c],Dict(),Set{String}())
            @test length(r.seed.offsets)==25
            if i==6
                @test detail.failed=="condition" && prediction.moves
            elseif i==7
                @test prediction.guard.basis==(3,6)
                @test detail.moves && d.samples[6].command!=c
            elseif i==9
                # The front-only reader really predicts the observed stop.
                # An incomparable historic explanation predicts a move.
                # Neither the unsupported rows nor the receipt may break the tie.
                @test detail.actual==M.ZERO && isnothing(detail.correct)
                @test isnothing(prediction.moves) && isnothing(prediction.step)
                @test prediction.guaranteed==1 && prediction.guard.status=="disagreement"
                rivals=prediction.guard.alternatives
                @test [x.key for x in rivals]==[[3],[1,2],[1,6],[2,4],[4,5,6]]
                @test [x.answer for x in rivals]==[1,nothing,2,nothing,1]
                @test prediction.guard.ops[only(first(rivals).key)]=="histogram(enter(turn0))"
                @test first(rivals).support==[6] && rivals[3].support==[2,7]
                groups=Dict(s.event=>s.event for s in d.samples)
                trial=M.plan(d,[c],groups,Set{String}()).trial
                @test trial.kind=="moves" && trial.guaranteed==1 && isempty(trial.forecast)
                @test isnothing(only(only(M.plan(d,[c],Dict(),Set(["6"])).models).predictions).guard)
                nofailure=M.plan(d,[c],Dict(),Set{String}();mode="no_failure")
                @test only(only(nofailure.models).predictions).moves
                @test_throws ErrorException M.reissue(p,d,[(1,-1,-1)],Dict(),Set{String}())
                changed=deepcopy(p)
                pop!(only(only(changed.models).predictions).entering)
                @test_throws ErrorException M.reissue(changed,d,[c],Dict(),Set{String}())
                @test_throws ErrorException M.measure(changed,c,d.frame,frames)
                # Evidence after withdrawing one complete source is
                # distinct from stitching fragments of two proofs.
                @test length(r.roots)>1
                rebound=only(M.plan(d,[c],Dict(),Set([r.born])).models)
                @test rebound.born!=r.born && rebound.state=="ready" && 1 ∉ rebound.slots
                @test only(M.plan(d,[c],Dict(),Set(string.(r.roots))).models).state=="withdrawn"
            elseif i==43
                @test detail.moves && !detail.position && detail.failed=="displacement"
                @test !isnothing(prediction.guard)
            else
                again=only(only(M.plan(d,[d.samples[43].command],Dict(),Set{String}()).models).predictions)
                @test !isnothing(again.guard)
                again.moves===true && @test !isnothing(again.motion)
            end
        end
    end

    @testset "配色重排和整体位移，禁止以共同平移替代整体" begin
        replay("wa30",6) do i,d,c,p,frames
            i in (2,6) || return
            j=only(findall(x->x.seed.kind=="union",p.models))
            result=M.measure(p,c,d.frame,frames).details[j]
            @test M.reissue(p,d,[c],Dict(),Set{String}())
            @test result.group=="rearranged"
            if i==2
                @test result.actual==(0,4) && result.parts==[(0,7),(0,3)]
                @test !result.coupling.same && isnothing(result.loss)
            else
                @test result.correct && result.cross
                @test only(p.models[j].predictions).assignment.method=="transport"
                @test !p.models[j].coupling.unconditional
                changed=deepcopy(p)
                changed.models[j].seed.offsets[1]=(23,42)
                @test_throws ErrorException M.measure(changed,c,d.frame,frames)
                @test_throws ErrorException M.reissue(changed,d,[c],Dict(),Set{String}())
            end
        end
    end

    @testset "共同作用局部撤回，继续跟踪分解后的成员" begin
        replay("ar25",4) do i,d,c,p,frames
            i in (3,4) || return
            joint=only(p.models)
            detail=only(M.measure(p,c,d.frame,frames).details)
            @test joint.coupling.positive==[1,2]
            @test M.reissue(p,d,[c],Dict(),Set{String}())
            if i==3
                @test detail.loss.split.solutions==[[1]]
                @test detail.coupling.same===false
                @test joint.coupling.unconditional
            else
                @test detail.status=="unbound" && detail.coupling.parts==[(3,0),(-3,0)]
                @test !joint.coupling.unconditional && joint.coupling.negative==[3]
                changed=deepcopy(p)
                pop!(only(changed.models).coupling.positive)
                @test_throws ErrorException M.reissue(changed,d,[c],Dict(),Set{String}())
            end
        end
    end

    @testset "中间帧合并保留邻接及恢复反例" begin
        replay("lf52",151) do i,d,c,p,frames
            i==151 || return
            b=only(M.measure(p,c,d.frame,frames).bridges)
            @test b.arity==4 && b.phase==1 && b.restored && length(b.groups)==4 && length(b.added)==8
            @test isempty(M.bridges(d.frame,frames[end:end]))
            wrong=deepcopy(frames)
            x,y=D.point(size(d.frame,2),first(first(b.groups)))
            wrong[b.phase][y+1,x+1]=UInt8((b.color+1)%16)
            @test b ∉ M.bridges(d.frame,wrong)
            @test all(k->D.ink(d.frame,k)==D.ink(last(frames),k)==b.color,Iterators.flatten(b.groups))
        end
    end
end

N.with_backend(cases,N.contract())
end
