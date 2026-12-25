# Run with the ordered source root and the tree providing the original replay driver.
using Test
length(ARGS)==2 || error("source and experiment roots required")
const scripts=joinpath(@__DIR__,"..","bench")
append!(ARGS,["-","-","-",joinpath(ARGS[2],"tests","bench","v21_path_freeze.jl"),joinpath(scripts,"v21_advance_state.jl")])
include(joinpath(scripts,"v21_advance_freeze.jl"))

function test_bank(progress)
    bank=Effects.SweepBank()
    blank=fill(UInt8(3),5,17)
    axis=Effects.Sweep(2,size(blank,1),size(blank,2),3,9)
    t=bank.tracks[axis]=Effects.SweepTrack()
    current=copy(blank)
    for (i,q) in pairs(progress)
        screen=copy(blank)
        screen[2,1:q].=9
        cmd=(isodd(i) ? 3 : 1,-1,-1)
        row=Effects.EffectTrial(current,screen,cmd,string(i),string(i-1),sum(current.!=screen),1)
        Effects.advance_sweep!(t,axis,row,i)
        push!(bank.history,row)
        current=screen
    end
    bank,axis,current
end

@testset "rates are frozen from earlier readings" begin
    @test isempty(continued_counts(Int[],0,5))
    @test isempty(continued_counts([1,1,4],2,5))
    @test_throws ArgumentError continued_counts([1],2,5)
    @test continued_counts([1,1,1],2,3)==[2,3,4,5]
    @test continued_counts([0,1,0,1,0,1],6,4)==[3,3,4,4,5]
    for values in ([1,0,1,1,0,1],[0,0,1,0,0,1],[1,2,1,1,2,1],[0,0,0])
        frozen=copy(values)
        for tick in (0,2,length(values))
            table=continued_counts(values,tick,4)
            @test table[2]-table[1]==Effects.sweep_rate(values,tick)
            @test table[1]==sum(values[1:tick])
        end
        @test values==frozen
    end
end

@testset "project the clock only while its measured binding still holds" begin
    bank,axis,prior=test_bank([0,1,1,2,2,3])
    where=(0,1,1,0,17,3,9)
    d=(;axis=where,q=3,delta=0,stride=1,mode=:uniform,distinct=3)
    state=Effects.GeneratedEffects()
    state.sweeps=bank
    memory=Effects.Memory()
    _,branch=path_cursor(memory,state)
    defs=NamedTuple[d]
    create()=clock_cursor(state,branch,prior,defs,5)
    context=create()
    @test context.history===bank.history
    @test context.base.segment==bank.segment+1
    @test only(context.runs).program.schedule==[3,3,4,4,5,5]
    @test only(context.runs).program.support==string.(1:6)
    cmd=(1,-1,-1)
    charge_clock!(context,prior,cmd,Effects.Edit[],defs,prior)
    @test only(context.runs).elapsed==1
    yes,projected=Effects.sweep_predict(context,prior,cmd,Effects.Edit[])
    @test length(yes)==17
    @test only(projected).delta==1
    @test yes[axis.start+3axis.step]==9
    @test occursin("always,1,3,1",clock_notes(context))
    @test length(bank.history)==length(bank.tracks[axis].rows)==6
    @test d.q==3 && d.delta==0
    after=copy(prior)
    after[2,4]=9
    charge_clock!(context,prior,cmd,Effects.Edit[],projected,after)
    @test only(context.runs).elapsed==2
    @test only(last(Effects.sweep_predict(context,after,cmd,Effects.Edit[]))).delta==0
    no=create()
    charge_clock!(no,prior,cmd,Effects.Edit[],defs,after)
    @test only(no.runs).reason==:interrupted
    rejected=create()
    charge_clock!(rejected,prior,cmd,Effects.Edit[],defs,prior)
    Effects.sweep_predict(rejected,prior,cmd,Effects.Edit[];equalize=pairs->falses(length(pairs)))
    @test only(rejected.runs).reason==:disconnected
    revised=create()
    charge_clock!(revised,prior,cmd,Effects.Edit[],[merge(d,(;delta=1))],after)
    @test only(revised.runs).reason==:revised
    suppressed=create()
    charge_clock!(suppressed,prior,cmd,Effects.Edit[],[],after)
    @test only(suppressed.runs).reason==:absent
    @test isempty(clock_cursor(state,branch,prior,NamedTuple[],5).runs)
    @test bank.history[end].result==prior
    @test axis_for(where,prior)==axis
end

@testset "bounded clock support and gated continuation" begin
    bank,axis,image=test_bank([1,1,2])
    t=bank.tracks[axis]
    active=Set([(3,-1,-1)])
    observed=Set([(3,-1,-1),(1,-1,-1)])
    families=BitSet([3])
    @test !clock_admits(:clock_type,(1,-1,-1),active,observed,families)
    @test clock_admits(:clock_type,(3,-1,-1),active,observed,families)
    @test elapsed_counts(t,bank.history,:clock_type,false,active,observed,families)==([1,1],2)
    @test elapsed_counts(t,bank.history,:clock_type,true,active,observed,families)==(Int[],0)
    d=(;axis=(0,1,1,0,17,3,9),q=2,delta=0,stride=1,mode=:interval,distinct=2,
        interval=(;phase=3,lo=28,hi=30))
    forecast(row)=schedule_for(row,t,bank.history,nothing,active,observed,families,5)
    @test forecast(d)==(:always,[2,2,3])
    @test forecast(merge(d,(;mode=:command)))==(:unsupported,Int[])
    bad=deepcopy(bank)
    bad.history[end]=Effects.EffectTrial(image,image,(1,-1,-1),"-1","1",0,1)
    @test_throws ErrorException clock_programs(bad,image,[d],5)
end

@testset "posture hypotheses do not become observations" begin
    state=Effects.GeneratedEffects()
    memory=Effects.Memory()
    prior=fill(UInt8(2),6,7)
    prior[3:4,3:4].=4
    image=copy(prior)
    image[3:4,3:4].=3
    cmd=(1,-1,-1)
    Effects.rebind_learn!(state.rebindings,prior,cmd,(image,);event="3")
    cursor,branch=path_cursor(memory,state)
    missing=state_cursor(memory,state,branch,prior)
    @test !missing.attached
    q=state_cursor(memory,state,branch,image)
    @test q.attached
    @test branch.rebindings.covered!==state.rebindings.covered
    @test branch.rebindings.transport.under!==state.rebindings.transport.under
    @test branch.rebindings.convergence.active!==state.rebindings.convergence.active
    cursor.previous=Effects.Change("-1","3",cmd,size(image),Vector{Effects.Edit}[],Effects.edits(image,prior))
    state_step!(q,cursor,branch,image,prior,nothing)
    @test branch.rebindings.observed==prior
    @test state.rebindings.observed==image
    @test branch.rebindings.records===state.rebindings.records
    @test [r.event for r in state.rebindings.records]==["3"]
    @test branch.rebindings.serial==state.rebindings.serial==1
    @test length(split(state_note(q),'|'))==8
    @test_throws ErrorException state_step!(q,cursor,branch,image,prior,nothing)
    state_step!(missing,cursor,branch,image,prior,nothing)
    @test state_note(missing)=="detached"
end

@testset "withdraw only an unobserved patch origin" begin
    row=Effects.IndexedPatchCase("2",(4,-1,-1),(1,2),(4,2),UInt8[3],UInt8[7],Int[])
    patch=Effects.IndexedPatch((6,12),0x09,0x02,[(0,0),(2,0)],[(1,0)],[row])
    function image(x)
        frame=fill(UInt8(2),patch.size)
        frame[3,[x+1,x+3]].=patch.marker
        frame
    end
    @test conditional_patch(nothing,image(1))==(nothing,"absent")
    @test conditional_patch(patch,fill(UInt8(2),patch.size))==(nothing,"unaligned")
    @test conditional_patch(patch,image(1))==(patch,"known,9,2")
    @test conditional_patch(patch,image(4))==(patch,"known,9,2")
    @test conditional_patch(patch,image(7))==(nothing,"unseen,9,2")
    @test patch.history==[row]
end
