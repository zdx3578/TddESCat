using Test,TddESCat
@testset "邻接和落点同读时由前态距离生成带单位的差值阈值" begin
    T=TddESCat
    function trial(id,x,d1,d2,moved)
        before=zeros(UInt8,24,30)
        before[12,x+1]=4
        isnothing(d1) || (before[12-d1,x+1]=7)
        before[12+d2,x+1]=8
        after=copy(before)
        if moved
            after[12,x+1]=0
            after[12,x+3]=4
        end
        sample=T.MotionExample(id,"pre"*id,1,before,after,Int[])
        T.PublicTrial(sample,Dict("id"=>1))
    end
    rows=[trial("a",6,3,4,true),trial("b",6,4,3,false),trial("c",6,8,9,true),trial("d",6,9,8,false)]
    shape=T.point_component(T.public_components(first(rows).sample.before),(6,11))
    effect=T.EffectModel(:translation,T.shape_template(shape),nothing,[2,0],T.MotionShape(),false)
    rule=T.JointMechanism("gap",1,[effect],[],"a",[T.anchor(shape)],[(0,0)],UInt8[0],nothing,nothing)
    limits=(;allow_full_frame=false,context_radii=(),history_lengths=())
    fit(rows)=T.fit_joint_condition(rule,rows,limits)
    atoms(m)=[T.inner_predicate(a) for g in m.condition.atoms for a in T.guard_leaves(g)]
    derived(m)=filter(a->a isa T.GapGuard,atoms(m))
    model=fit(rows)
    @test model.condition.complete && model.condition.feasible
    p=only(derived(model))
    @test (p.op,p.left,p.right,p.minimum,p.positive)==(:margin,7,8,0,false)
    @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(p))))==p
    @test T.restore_dimension(T.parse_json(T.canonical_bytes(T.dimension_material(T.contrast_definition(p)))))==T.contrast_definition(p)
    held=[trial("e",17,5,6,true),trial("f",17,6,5,false),trial("g",17,nothing,5,false)]
    cases=NamedTuple[]
    for (row,answer) in zip(held,(T.proven,T.disproven,T.unknown_truth))
        frame=row.sample.before
        groups=T.public_components(frame)
        subject=T.point_component(groups,(17,11))
        binding=T.MotionBinding(subject,T.anchor(subject))
        @test T.evaluate_predicate(p,frame,binding,(2,0),Int[])==answer
        prediction=T.candidate_evaluation(model,frame,groups,T.enclosure_pairs(groups),row.action,Int[];relative_transfer=true)
        @test prediction.truth==answer
        push!(cases,(;frame=[collect(r) for r in eachrow(frame)],support=subject,truth=string(answer)))
    end
    @test !fit([rows;trial("revoked",6,3,4,false)]).condition.feasible
    @test first(derived(fit(rows[1:2]))).op==:nearest
    names=Set(String(T.contrast_definition(a).name) for a in derived(fit(rows[1:2])))
    without=T.fit_joint_condition(rule,rows[1:2],merge(limits,(contrast_ablation=names,)))
    @test only(derived(without)).op==:margin
    without_all=T.fit_joint_condition(rule,rows,merge(limits,(contrast_ablation=:all,)))
    @test isempty(derived(without_all))
    tied=[trial("i",6,3,3,true),trial("j",6,3,8,false),
          trial("k",6,8,3,false),trial("l",6,8,8,true)]
    combined=fit(tied)
    @test combined.condition.complete && combined.condition.feasible
    @test Set(p.left for p in derived(combined))==Set((7,8))
    @test_throws ArgumentError T.GapGuard(:margin,2,2,0,true)
    @test_throws ArgumentError T.GapGuard(:nearest,2,3,0,true)
    if haskey(ENV,"TDDE_GAP_CASE")
        T.atomic_json(ENV["TDDE_GAP_CASE"],(;atom=T.predicate_record(p),cases))
    end
end

@testset "不规则支撑的外部最短距离与穷举格点相符" begin
    T=TddESCat
    frame=UInt8[mod(x^2+y,9) for y in 1:9,x in 1:12]
    for cells in (Set([(0,0)]),Set([(0,0),(8,1),(4,4)]),Set([(11,8),(7,0)]))
        expected=Dict{Int,Int}()
        for y in 0:8,x in 0:11
            (x,y) in cells && continue
            c=Int(frame[y+1,x+1])
            d=minimum(abs(x-u)+abs(y-v) for (u,v) in cells)
            expected[c]=min(d,get(expected,c,100))
        end
        @test T.support_distances(frame,cells)==expected
    end
end

@testset "反例筛选可跨越无关参照色，无法单独区分时保留局部合取" begin
    T=TddESCat
    function collect_cuts(profiles,positive)
        observations=map(profiles) do values
            frame=zeros(UInt8,18,18)
            frame[2,2]=4
            for (k,d) in pairs(values)
                frame[2,2+d]=6+k
            end
            (;before=frame)
        end
        cuts=T.GapGuard[]
        T.gap_contrasts!(observations,fill(Set([(1,1)]),length(profiles)),positive,ones(Int,length(profiles))) do p,v,b
            push!(cuts,p)
            return true
        end
        return cuts
    end
    rows=[(2,5,8),(2,4,9),(5,8,11),(5,9,12)]
    @test only(collect_cuts(rows,[true,false,true,false]))==T.GapGuard(:margin,7,9,-6,true)
    pieces=collect_cuts([(3,),(5,),(7,)], [false,true,false])
    @test Set(pieces)==Set([T.GapGuard(:nearest,7,nothing,5,true),T.GapGuard(:nearest,7,nothing,6,false)])
    # A tie against either anchored counterexample rules out a strict cut.
    for seed in 1:25
        profiles=[Dict(c=>mod(3*c*i+seed*c*c+i*i,11) for c in 0:9) for i in 1:7]
        yes,no=[1,3,5],[2,4,6,7]
        got=T.distance_candidates(profiles,collect(0:9),yes,no)
        @test allunique(got)
        for a in 0:8,b in a+1:9
            diff(i)=profiles[i][a]-profiles[i][b]
            lo,hi=extrema(diff,yes)
            neglo,neghi=extrema(diff,no)
            (hi<neglo || neghi<lo) && @test (a,b) in got
        end
    end
end
