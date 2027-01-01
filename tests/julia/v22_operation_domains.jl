module DomainTests
using TddESCat, Test, SHA
const T=TddESCat
const N=T.NativeActionCategory
const D=T.OperationDomains
const M=T.MotionRevisions

function original()
    path=joinpath(@__DIR__,"../../docs/changelog/2026-12-26-V21共同程序与参照系",
        "多维偏序递归商算子实发/evidence/final/public/tr87-cd924810.jsonl.gz")
    raw=read(path)
    @assert bytes2hex(sha1(vcat(codeunits("blob $(length(raw))\0"),raw)))=="383743658fda3de35b35bd90da34c405bf998012"
    io=T.CodecZlib.GzipDecompressorStream(IOBuffer(raw))
    try
        @assert T.parse_json(readline(io))["kind"]=="reset"
        receipt=T.parse_json(readline(io))
        @assert receipt["kind"]=="receipt"
        permutedims(reduce(hcat,UInt8.(r) for r in last(receipt["value"]["frame"])))
    finally
        close(io)
    end
end

# This enumerator does not consume the searcher's masks or witnesses.
function oracle(frame,offsets,universe)
    w,h=reverse(size(frame))
    masks=[BitVector(0<=x+dx<w && 0<=y+dy<h for (x,y) in universe) for (dx,dy) in offsets]
    decision(selection)=foldl((z,i)->z .& masks[i],selection;init=trues(length(universe)))
    truth=decision(eachindex(masks))
    solutions=Set{Vector{Int}}()
    for code in 0:(1<<length(masks))-1
        selected=[i for i in eachindex(masks) if !iszero(code & (1<<(i-1)))]
        decision(selected)==truth || continue
        all(i->decision(setdiff(selected,[i]))!=truth,selected) && push!(solutions,selected)
    end
    universe[truth],solutions
end

function run(worker)
    @testset "完整写回定义域与替代实现" begin
        frame=original()
        pts=[(x-1,y-1) for y in axes(frame,1) for x in axes(frame,2) if frame[y,x]==0]
        @test length(pts)==14
        offsets=[p.-pts[1] for p in pts]
        result=D.frame_writes(frame,pts;worker,alternatives=true)
        @test result.native && result.programs.complete && length(result.proofs)==14
        @test length(result.anchors)==5168 && length(result.legal)==3120
        @test Set(result.legal)==Set((x,y) for x in 0:59 for y in 0:51)
        positions,all_checks=oracle(frame,offsets,result.anchors)
        @test positions==result.legal && all_checks==Set(result.programs.checks)
        @test length(all_checks)==72
        @test [count(c->length(c)==i,all_checks) for i in 2:4]==[2,34,36]
        @test isempty(reduce(intersect,all_checks))
        @test Set(c for c in all_checks if length(c)==2)==Set([[1,14],[5,10]])
        for (choices,proof) in zip(result.programs.checks,result.programs.witnesses)
            @test reduce((a,b)->a .& b,result.columns[choices])==result.admissible
            @test all(w->!result.admissible[w.occurrence] && all(j->result.columns[j][w.occurrence]==
                (j!=w.column),choices),proof)
        end
        println("complete writes ",length(positions),"/",length(result.anchors),
            " implementations ",length(all_checks)," visited ",result.programs.visited)
        holes=D.write_preimage([(2,2),(2,3),(3,2)],[(0,0),(0,1)];worker,alternatives=true)
        @test holes.legal==[(2,2)] && holes.native
        @test isempty(D.write_preimage([(1,1)],[(0,0),(0,2)];worker).legal)
        @test !D.write_preimage([(1,1)],[(0,0),(0,2)];alternatives=true,limit=1).programs.complete
        @test_throws ArgumentError D.frame_writes(frame,[(0,0),(0,0)])
        @test_throws OverflowError D.destination((typemax(Int),0),(1,0))
        failure=Ref{Any}(nothing)
        body=(;origin=(1,1),offsets=[(0,0),(1,0)])
        @test isnothing(M.translated_call((;frame),body,(62,0),[1,1],(;step=(62,0));
            on_undefined=x->failure[]=x))
        @test failure[].failure==(;member=2,target=(64,1))
    end
    @testset "同发生的拉回、两个方向和未知" begin
        vals=Union{Nothing,Bool}[false,true,nothing]
        q=(;scope="purpose-1",ids=["r$i" for i in 1:18],condition=repeat(vals,inner=3,outer=2),
            effect=repeat(vals,6))
        @test_throws ErrorException N.predicate_regions!(nothing,[q])
        @test_throws ArgumentError N.predicate_regions!(worker,[merge(q,(;ids=fill("r",18)))])
        @test_throws ArgumentError N.predicate_code(1)
        alt=merge(q,(;scope="purpose-2",ids=reverse(q.ids)))
        sub=(;scope="other",ids=["i","j"],condition=[true,false],effect=[true,false])
        empty=(;scope="empty",ids=String[],condition=Bool[],effect=Bool[])
        a,b,c,e=N.predicate_regions!(worker,[q,alt,sub,empty])
        @test a.seal!=b.seal && a.arrows==b.arrows && a.rows==b.rows
        @test !a.complete && a.support==["r5","r14"] && a.untriggered==["r1","r10"]
        @test a.necessary_counterexamples==["r2","r11"] && !a.arrows.necessary.included
        @test a.sufficient_counterexamples==["r4","r13"] && !a.arrows.sufficient.included
        @test b.necessary_counterexamples==["r17","r8"]
        @test length(a.missing_condition)==6 && length(a.missing_effect)==6
        @test c.arrows.necessary.included && c.arrows.sufficient.included && c.complete
        @test isempty(e.support) && isempty(e.rows[1])
        raw=[1,1,0,0,0,0,1,1,0,0,0,0,1,1,1,1]
        @test only(N.predicate_reply(raw,[[5]])).necessary.rows==[1]
        for i in eachindex(raw)
            changed=copy(raw)
            changed[i]+=1
            @test_throws ErrorException N.predicate_reply(changed,[[5]])
        end
    end
end
N.with_backend(N.contract()) do
    run(N.CHANNEL[])
end
end
