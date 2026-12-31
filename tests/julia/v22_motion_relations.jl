module RelationRevisionTests
using TddESCat, Test
const M=TddESCat.MotionRevisions
const N=TddESCat.NativeActionCategory

function cases()
    before=UInt8[1 2 3 0 0 0 0]
    after=UInt8[0 0 0 2 3 1 0]
    function inspect(a,b,c;event="next",command=(1,-1,-1),limit=4096)
        M.relation_revision(c,"support","origin",event,command,a,b;limit)
    end
    row=inspect(before,after,[1,2,3])
    @test row.same && !row.authority && row.join.step==(3,0) && row.split.protect==[(2,3)]
    block=only(row.join.blocks)
    @test block.solutions==[[1,2],[1,3],[2,3]] && block.basis==[1,2]
    @test block.deletion==[(1,1),(2,1),(3,2)]
    @test row.join.rows==[(1,4,1),(3,6,1),(2,5,1)]
    @test row.seal!=inspect(before,after,[1,2,3];event="other").seal
    @test row.seal!=inspect(before,after,[1,2,3];command=(6,0,1)).seal
    short=only(inspect(before,after,[1,2,3];limit=1).join.blocks)
    @test short.status=="limited" && isempty(short.solutions) && short.basis==block.basis
    @test_throws ErrorException inspect(before,after,[1,1,3])
    @test_throws ErrorException inspect(before,after,[1,2];command=(7,-1,-1))
    @test isnothing(inspect(before,before,[1,2,3]))
    @test isnothing(inspect(before,after,[1]))
    # Both pairs change internally. No observed equation licenses
    # identifying them with one another.
    pairs=inspect(UInt8[1 2 3 4],UInt8[2 1 4 3],[1,2,3,4])
    @test pairs.join.projection==[1,1,2,2] && pairs.join.step==(0,0)
    @test getproperty.(pairs.join.blocks,:solutions)==[[[1]],[[2]]]
    @test first(pairs.join.blocks).independent==[(1,3)]
    @test pairs.join.rows==[(1,1,2),(3,3,2)]
    @test first(pairs.join.blocks).basis==[1]
    # One missing member neither protects nor refutes a known pair.
    partial=inspect(UInt8[1 2 3 0 0],UInt8[0 1 0 0 2],[1,2,3])
    @test !partial.same && isnothing(partial.join) && partial.known==[1,2]
    @test partial.split.colors==[1,2] && partial.split.separate==[(1,2)] && isempty(partial.split.protect)
    hole=inspect(UInt8[1 0 0], UInt8[0 2 0], [1,2])
    @test hole.same && isnothing(hole.split) && isempty(hole.known) && only(hole.join.blocks).members==[1,2]
end

@testset "同令下的共同位移和联合支持分别修订，按成员行审查全部连接" begin
    cases()
    N.with_backend(cases,N.contract())
end

function relative_cases()
    cmd=(1,-1,-1)
    yes=[(1,0),(1,0)]
    no=[(3,0),(-1,0)]
    other=[(0,1),(0,1)]
    function point(slot,a,b,parts)
        (;slot,event="e$slot",command=cmd,positions=[a,b],shapes=[[(0,0)],[(0,0)]],parts)
    end
    firstcase=point(1,(1,1),(3,1),yes)
    second=point(2,(4,1),(2,1),no)
    model=(;id="body",seed=(;kind="union",colors=[1,2]),pieces=[firstcase,second])
    at(a,b)=Dict(1=>[a],2=>[b])
    current=at((10,12),(8,12))
    plan(m=model,x=current;invalid=String[],mode="full",start=1,refine_parts=true)=
        M.decompose(m,x,[cmd],Set(invalid),start,mode;refine_parts)
    ready=plan()
    h=only(ready.hypotheses)
    r=h.refinement
    @test !r.authority && r.shared && r.precise.status=="defined" && r.query==[-2,0]
    @test isnothing(r.old) && isnothing(r.general) && !h.conditional && h.parts==no
    @test only(r.precise.alternatives).support==[2] && only(only(r.precise.alternatives).deletions)==(1,2)
    translated=only(plan(model,at((24,22),(22,22))).hypotheses)
    @test translated.parts==no && translated.refinement.precise==r.precise && translated.refinement.ref!=r.ref
    @test only(plan(model,at((8,12),(10,12))).hypotheses).parts==yes
    for legacy in (plan(;refine_parts=false),plan(;invalid=[r.source]),plan(;invalid=[r.ref]),
                   (plan(;mode) for mode in ("no_failure","no_discovery","no_retention"))...)
        before=only(legacy.hypotheses)
        @test isnothing(before.parts) && isnothing(before.conditional) && !hasproperty(before,:refinement)
    end
    @test only(plan(;invalid=["e2"]).hypotheses).parts==yes
    @test only(plan(;start=2).hypotheses).parts==no
    @test isempty(plan(model,Dict(1=>[(1,1)])).hypotheses)
    observed=M.component_outcome(ready,cmd,no).refined
    @test observed.positions && observed.conditional && observed.known && !observed.authority
    @test !M.component_outcome(ready,cmd,yes).refined.positions
    @test isnothing(M.component_outcome(ready,cmd,[nothing,(1,0)]).refined.positions)
    for damage in (merge(h,(;parts=yes)),merge(h,(;refinement=merge(r,(;ref="detached")))))
        @test_throws ErrorException M.component_outcome(merge(ready,(;hypotheses=[damage])),cmd,no)
    end
    missing=only(plan(model,at((8,12),(11,12))).hypotheses).refinement
    @test missing.precise.status=="outside_image" && isnothing(missing.anchored)
    capped=M.part_refinement(model,model.pieces,current,cmd,nothing;limit=1).refinement
    @test capped.precise.status=="limited" && isnothing(capped.anchored)
    conflict=merge(model,(;pieces=[firstcase,point(2,(3,1),(5,1),no)]))
    absolute=plan(conflict,at((3,1),(5,1)))
    answer=only(absolute.hypotheses)
    @test answer.refinement.precise.status=="inseparable" && isnothing(answer.parts)
    @test answer.refinement.anchored.candidate==no && !answer.refinement.anchored.authority
    @test !M.component_outcome(absolute,cmd,yes).refined.absolute && isnothing(answer.conditional)
    alt=merge(model,(;pieces=[firstcase,point(2,(3,1),(2,2),no)]))
    split=only(plan(alt,at((2,2),(4,3))).hypotheses)
    @test split.refinement.precise.status=="disagreement" && isnothing(split.refinement.anchored)
    # The two displacements differ, but both preserve a common translation.
    constant=merge(model,(;pieces=[firstcase,point(2,(4,1),(2,1),other)]))
    retained=plan(constant)
    @test only(retained.hypotheses).conditional && only(retained.hypotheses).parts==other
    @test isnothing(M.component_outcome(retained,cmd,other).refined.conditional)
    three=merge(model,(;pieces=[firstcase,second,point(3,(7,2),(8,3),other)]))
    mixed=only(plan(three).hypotheses)
    @test !mixed.refinement.shared && mixed.refinement.general.status=="defined" && mixed.parts==no
end

@testset "从不同位移回找归一化丢失的相对原点，单独结算绝对坐标" begin
    relative_cases()
    N.with_backend(relative_cases,N.contract())
end
end
