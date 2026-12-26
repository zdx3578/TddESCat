using Test,TddESCat
module PhaseRegionTests
using Test,TddESCat
const A=TddESCat.AdjacentEffects
const C=(3,-1,-1)

function screen(n;h,w,colour,turned)
    before=fill(UInt8(1),h,w)
    before[1,:].=6
    before[1,1:n].=5
    before[4:3+2div(n,2),:].=colour
    turned ? permutedims(before) : before
end

function observe!(state,before,after,k)
    delta=A.edits(before,after)
    bank=state.sweeps
    row=A.EffectTrial(before,after,C,string(k),string(k-1),length(delta),bank.segment)
    A.sweep_learn!(bank,row,delta)
    A.section_changes!(state.sections,bank,delta)
end

@testset "由稀疏时钟与密集截面生成未见放置" begin
    for turned in (true,false), (h,w,colour) in ((22,31,9),(27,35,7))
        image(n)=screen(n;h,w,colour,turned)
        state=A.GeneratedEffects()
        for i in 1:6
            observe!(state,image(i-1),image(i),i)
        end
        before=image(6)
        waiting,p=A.generated_endpoint(state,before,C,A.edits(before,image(8)))
        @test p.section.mode==:waiting
        @test waiting==A.edits(before,image(7))
        observe!(state,image(6),image(7),7)
        calls=Any[]
        equalize(pairs)=(push!(calls,pairs);A.local_equalizer(pairs))
        change,facts=A.generated_endpoint(state,image(7),C,A.Edit[];equalize)
        @test facts.section.mode==:bound
        @test facts.section.offset==2
        @test facts.section.phase.period==2
        @test facts.section.sources==["2","4","6"]
        @test facts.section.axis==(turned ? 2 : 1)
        @test change==A.edits(image(7),image(8))
        @test !isempty(calls)
        @test isnothing(last(A.generated_endpoint(state,image(7),(7,-1,-1),A.Edit[])).section)
        @test isnothing(last(A.section_effect(state.sections,state.sweeps,image(7),C,Dict(),A.Edit[])))
        observe!(state,image(7),image(8),8)
        @test last(A.generated_endpoint(state,image(8),C,A.Edit[])).section.mode==:waiting
        # A competing explanation with equal evidence must not be selected
        # on the basis of dictionary order.
        k=only(keys(state.sections.crossings))
        state.sections.crossings[(3-k[1],k[2])]=state.sections.crossings[k]
        @test isnothing(A.section_selection(state.sections,state.sweeps))
    end
    @test A.section_residues([0,1,256,257,513,558],301,257,A.local_equalizer)==
        [false,false,false,true,false,true]
    @test_throws ErrorException A.section_residues([1,2],2,1,_ -> Bool[])
    @test !A.section_compatible(UInt8[1 2],UInt8[1 4],BitSet([1]))
    @test A.section_compatible(UInt8[1 2],UInt8[1 4],BitSet([2]))
end

@testset "剥离独立相位后用等化子检验作用域外的共同读数" begin
    for axis in 1:2
        turn(m)=axis==1 ? copy(m) : permutedims(m)
        input=fill(UInt8(1),5,7)
        output=copy(input)
        output[1,2:7].=9
        prior=(;original=turn(input),result=turn(output),event="a")
        next=copy(input)
        next[2:3,:].=2
        next[1,1]=4
        second=(;original=turn(next),result=turn(output),event="b")
        st=(;lo=2,hi=3,clock=BitSet([1]),axis)
        readback(x,rows,n;eq=A.local_equalizer)=
            A.section_witness(st,turn(x),rows,eachindex(rows),prior,n,eq)
        same=readback(next,[prior],0)
        @test (same.status,same.size,same.result,same.groups)==(:same,20,6,2)
        next[1,2]=9
        @test readback(next,[prior],1).status==:unconfirmed
        @test readback(next,[prior,prior],1).status==:unconfirmed
        @test readback(next,[prior,merge(second,(;result=turn(input)))],1).status==:unconfirmed
        proof=readback(next,[prior,second],1)
        @test (proof.status,proof.support,proof.origin,proof.result)==(:repeated,["a","b"],1,5)
        next[1,3:4].=9
        @test readback(next,[prior,second],3).status==:near_result
        @test readback(output,[prior,second],6).status==:near_result
        @test_throws ErrorException readback(next,[prior],2)
        @test_throws ErrorException readback(next,[prior],3;eq=_ -> Bool[])
    end
end

end
