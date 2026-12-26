module HoldConditions
using Test,TddESCat
const A=TddESCat.AdjacentEffects
const N=TddESCat.NativeActionCategory
const cmd=(6,1,1)
const menu=[6,2,1]
function frame(tag)
    f=fill(UInt8(7),4,4)
    f[4,4]=tag
    f
end
function remember!(bank,event,f,frames;command=cmd,available=menu)
    A.ordered_learn!(bank,f,A.concrete(string(event),"before",command,f,frames);menu=available)
end
function assess(memory;f=frame(10),n=1,command=cmd,available=menu,edits=NTuple{5,Int}[],state=:uncertain)
    forecast=(;command,edits,expects_empty=false,reads=String[])
    ordered=(;version=1,status=state,count=n,sources=["2"],windows=Vector{A.Edit}[],
              unknown=:content,counterexamples=String[])
    TddESCat.hold_commitment(memory,f,command,available,forecast,(;ordered))
end

@testset "共同读数、最小区别及每一帧保持" begin
    N.with_backend(N.contract()) do
        m=A.Memory(;solve=N.solve)
        b=m.generated.ordered
        prior=frame(1)
        prior[2,3]=9
        remember!(b,1,prior,[frame(3),prior])
        for k in 2:3
            remember!(b,k,frame(k),[frame(k)])
        end
        remember!(b,4,frame(3),[frame(3)])
        remember!(b,5,frame(4),[frame(4)];available=[6])
        @test isnothing(last(assess(m)))
        remember!(b,6,frame(4),[frame(4)])
        N.begin_dispatch!()
        f,g,p=assess(m)
        @test p.support==["2","3","6"]
        @test p.sources==["1","2","3","4","6"]
        @test p.mask==2
        @test f.expects_empty && isempty(f.edits)
        @test g.ordered.status==:induced_hold && length(g.ordered.windows)==1 && isempty(only(g.ordered.windows))
        @test Set(f.reads)==Set(p.sources)
        proof=N.certificate()
        if !isnothing(proof)
            @test first(proof.covers).mask==2 && length(proof.equalizers)==1
        end
        if haskey(ENV,"TDDE_HOLD_CASE")
            encode(x)=bytes2hex(vec(permutedims(x)))
            evidence=[(;r.command,r.menu,r.event,start=encode(r.prior),images=encode.(A.recorded_images(r))) for r in b.cases]
            ticket=(;version=50,generation=g,forecast=f,reads=f.reads,holding=p,category=proof)
            TddESCat.atomic_json(ENV["TDDE_HOLD_CASE"],(;evidence,ticket,menu,screen=encode(frame(10)),width=4))
        end
        @test isnothing(last(assess(m;f=frame(2))))
        @test isnothing(last(assess(m;command=(7,-1,-1))))
        @test isnothing(last(assess(m;available=[6])))
        @test isnothing(last(assess(m;state=:process)))
        @test isnothing(last(assess(m;edits=[(1,1,1,7,8)])))
        @test isnothing(last(assess(m;n=2)))
        remember!(b,7,frame(5),[frame(8),frame(5)])
        @test isnothing(last(assess(m)))
        A.ordered_break!(b)
        @test A.hold_reading(b,length(b.cases)+1,frame(6),cmd)[4:7]==(-1,-1,-1,-1)
        @test first(A.hold_reading(b,1,frame(6),(1,-1,-1)))==-1
        @test A.hold_reading(b,1,frame(6),(6,0,0))[3]==5
    end
end
end
