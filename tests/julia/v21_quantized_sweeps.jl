module QuantizedSweepsTests
using Test,TddESCat
const A=TddESCat.AdjacentEffects
const move=(3,-1,-1)
const click=(6,0,0)

function display(k;turn=false,reverse=false,colors=(4,2),width=2,scale=2,extent=7)
    image=fill(UInt8(7),width+7,extent*scale)
    image[3:2+width,:].=first(colors)
    image[3:2+width,1:k*scale].=last(colors)
    reverse && (image=image[:,end:-1:1])
    turn ? permutedims(image) : image
end

function sample!(bank,k,v,c=move;options...)
    p,q=display(k;options...),display(v;options...)
    edits=A.edits(p,q)
    i=length(bank.history)
    row=A.EffectTrial(p,q,c,string(i+1),string(i),length(edits),bank.segment)
    A.sweep_learn!(bank,row,edits)
end

@testset "平行显示共同读取与计时条件" begin
    for turn in (true,false), reverse in (true,false), colors in ((2,5),(6,1)), width in (2,3)
        opts=(;turn,reverse,colors,width)
        bank=A.SweepBank()
        for (a,b,c) in [(0,0,move),(0,1,move),(1,1,click),(1,2,move),(2,2,move),(2,3,move)]
            sample!(bank,a,b,c;opts...)
        end
        frame=display(3;opts...)
        result=display(4;opts...)
        empty=A.Edit[]
        seen=Ref(0)
        compare(pairs)=(seen[]+=1; A.local_equalizer(pairs))
        values,rows=A.sweep_predict(bank,frame,move,empty;equalize=compare)
        @test seen[]==1
        @test length(rows)==width && all(s->s.mode==:quantized && s.delta==2,rows)
        @test count(s->haskey(s,:quantized),rows)==1
        proof=first(rows).quantized
        @test proof.gated && !proof.lag && proof.phase==5 && proof.duration==10
        @test proof.sources==string.(1:6)
        @test A.sweep_apply(frame,empty,values)==sort!(A.edits(frame,result))
        values,rows=A.sweep_predict(bank,frame,click,empty)
        @test all(r->r.delta==0,rows) && isempty(A.sweep_apply(frame,empty,values))
        body=A.Edit[(0,0,7,1)]
        values,rows=A.sweep_predict(bank,frame,click,body)
        @test first(rows).quantized.external && all(r->r.delta==2,rows)
        @test A.sweep_apply(frame,empty,values)==sort!(A.edits(frame,result))
        @test_throws ErrorException A.sweep_predict(bank,frame,move,empty;equalize=_ -> falses(0))
        _,rows=A.sweep_predict(bank,frame,move,empty;equalize=p->falses(length(p)))
        @test !any(r->r.mode==:quantized,rows)
        _,rows=A.sweep_predict(bank,frame,(7,-1,-1),empty)
        @test isempty(rows)
        bank.segment+=1
        _,rows=A.sweep_predict(bank,frame,move,empty)
        @test !any(r->r.mode==:quantized,rows)
        sample!(bank,0,0;opts...)
        sample!(bank,0,1;opts...)
        _,rows=A.sweep_predict(bank,display(1;opts...),move,empty)
        @test first(rows).quantized.phase==2
        sample!(bank,1,1;opts...)
        _,rows=A.sweep_predict(bank,display(1;opts...),move,empty)
        @test !any(r->r.mode==:quantized,rows)
    end
end

@testset "不同量化单位和未见位置" begin
    for extent in 7:12, ticks in (extent+3,extent+5), unit in (2,3)
        bank=A.SweepBank()
        stop=ticks-1
        for k in 1:stop
            sample!(bank,fld((k-1)*extent,ticks),fld(k*extent,ticks),move;scale=unit,extent)
        end
        track=first(t for t in values(bank.tracks) if length(t.distinct)>=3 && !t.broken)
        p=A.quantized_fit(track,bank.history,2,extent,false,false)
        @test !isnothing(p) && p.duration==ticks && p.phase==stop
        @test all(iszero(s[2]) for s in p.samples)
    end
end
end
