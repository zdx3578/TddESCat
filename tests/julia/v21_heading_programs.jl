module HeadingProgramTests
using Test,TddESCat
const A=TddESCat.AdjacentEffects
const move=(3,-1,-1)
const back=(4,-1,-1)
trial(f,g,c,i)=A.EffectTrial(f,g,c,string(i),"",count(f.!=g),1)

@testset "从朝向变化学习沿途读数并局部撤证" begin
    for swap in (false,true), flip in (false,true), gap in (1,2), ink in (2,8)
        jump=gap+2
        function image(x,pose;path=4,extra=false)
            f=fill(UInt8(7),10,7jump+3)
            for p in 2:jump:size(f,2)-jump
                f[3:4,p+2:p+jump-1].=path
            end
            function draw(x)
                f[3:4,x:x+1].=pose ? UInt8[ink 9; 9 9] : UInt8[9 ink; 9 9]
            end
            draw(x)
            extra && draw(2)
            flip && (f=reverse(f;dims=2))
            swap ? permutedims(f) : f
        end
        st=A.HeadingMemory()
        rows=[trial(image(2,false),image(2+jump,true),move,1)]
        pos=2+2jump
        c=image(pos,false)
        pred(f;action=move,values=Dict(1=>7),equalize=A.local_equalizer)=
            A.heading_effect(st,rows,f,action,values,A.Edit[];equalize)
        body,proof=pred(c)
        @test sort(body)==A.edits(c,image(pos+jump,true))
        @test proof.mode==:step && proof.source=="1" && proof.support==["1"]
        @test length(proof.passage)==2gap
        @test proof.passage==only(proof.paths)
        @test length(st.records)==1
        @test isnothing(last(pred(c;action=back)))
        @test isnothing(last(pred(c;action=(7,-1,-1))))
        @test isnothing(last(pred(c;values=Dict{Int,Int}())))
        @test isnothing(last(pred(image(pos,false;extra=true))))
        @test_throws ErrorException pred(c;equalize=_ -> BitVector())
        # Both destination and source agree, only the connector changed.
        wall=image(pos,false;path=0)
        edits,p=pred(wall)
        @test p.mode==:held && isempty(edits)
        @test p.passage!=only(p.paths)
        push!(rows,trial(image(pos,true),image(pos-jump,false),back,2))
        @test sort(first(pred(c;action=back)))==A.edits(c,image(pos-jump,false))
        push!(rows,trial(image(pos,true),image(pos+jump,false),move,3))
        @test isnothing(last(pred(c)))
        pop!(rows)
        @test first(pred(c))==body
        @test st.through==length(rows)==length(st.records)
        # A different independent mask may intersect the object.
        ix=findfirst(i->rows[1].original[i]!=rows[1].result[i],eachindex(c))
        @test isnothing(last(pred(c;values=Dict(ix=>7))))
        @test first(pred(c))==body
        @test isnothing(A.heading_record(trial(c,c,move,4),BitSet()))
        @test isnothing(A.heading_record(trial(c,wall,(6,1,3),5),BitSet()))
    end
end

@testset "用前沿上保持的参照值识别可见成员" begin
    for transposed in (false,true), barrier in (3,9)
        frame=fill(UInt8(0),9,11)
        frame[3,2:3].=[1,2]
        expected=copy(frame)
        expected[3,2:3].=0
        expected[3,5:6].=[2,1]
        expected[3,6]=barrier
        expected[4,:].=8
        f=zero(frame)
        g=copy(f)
        g[6,6]=barrier
        g[7,:].=8
        shape(v)=transposed ? permutedims(v) : v
        point(x,y)=transposed ? (y,x) : (x,y)
        axis=transposed ? 2 : 1
        section=(;axis,value=UInt8(8),source="w",offset=-3)
        bank=A.SectionHistory()
        bank.crossings[(axis,8)]=[A.SectionChange(1,7,6,7)]
        hist=[trial(shape(f),shape(g),move,"w")]
        cells(v)=A.RebindCell[(point(i-1,0)...,z) for (i,z) in pairs(v)]
        proof=(;origin=point(1,2),step=point(3,0),form=cells([1,2]),output=cells([2,1]),
            background=UInt8(0),mode=:step)
        infer(s=section,e=A.local_equalizer)=A.heading_crossing(bank,hist,shape(frame),s,proof,e)
        edits,trace=infer()
        @test edits==A.edits(shape(frame),shape(expected))
        @test trace.front.kept==[point(4,2)]
        @test trace.front.anchor==3
        @test trace.front.binds==["w","w"]
        @test trace.front.lines==[5,6]
        @test isnothing(infer(merge(section,(;source="future"))))
        @test isnothing(infer(merge(section,(;offset=-10))))
        @test_throws ErrorException infer(section,_ -> BitVector())
    end
end
end
