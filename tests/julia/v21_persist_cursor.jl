# Run with the pinned model, experiment root, GAP binary and GAP library roots.
using Test
length(ARGS)==4 || error("need source, experiment, gap, roots")
const roots=pop!(ARGS)
const gap=pop!(ARGS)
const upstream=joinpath(abspath(ARGS[2]),"tests","bench")
append!(ARGS,["-","-","-",joinpath(upstream,"v21_path_freeze.jl"),
    joinpath(upstream,"v21_advance_state.jl"),joinpath(upstream,"v21_advance_freeze.jl")])
include(joinpath(@__DIR__,"..","bench","v21_persist_freeze.jl"))

function blank_cursor(cap)
    ConditionCursor(nothing,nothing,nothing,String[],String[],cap)
end

function contact_case(n,copies,pigment,signal)
    shell=Cell[(x,y) for x in 0:n-1 for y in 0:n-1 if x in (0,n-1) || y in (0,n-1)]
    core=Cell[(x,y) for x in 1:n-2 for y in 1:n-2]
    shape=Effects.contact_shape((;width=n,height=n,primary=UInt8(pigment)),copies,UInt8(signal),shell,core)
    function image(index)
        frame=fill(UInt8(0),n+5,(copies+6)*n)
        for j in 1:copies
            origin=j==1 ? (2+index*n,2) : (3+(2+j)*n,2)
            for (x,y) in shell
                frame[y+origin[2]+1,x+origin[1]+1]=pigment
            end
            for (x,y) in core
                frame[y+origin[2]+1,x+origin[1]+1]=j==1 ? signal : 2
            end
        end
        frame
    end
    start=image(0)
    pose=Effects.contact_read(start,shape)
    @test !isnothing(pose)
    command=(4,-1,-1)
    row=Effects.RebindEvent("3",command,start,image(1),true)
    model=Effects.RebindContacts(Effects.ContactLaw(),shape,Effects.ContactRead[],copy(start),
        Effects.contact_members(shape,pose))
    @test Effects.contact_append!(model,row)
    bank=Effects.RebindMemory()
    bank.contacts=model
    push!(bank.records,row)
    bank.observed=row.after
    bank,command,image
end

function track_case()
    mask=Cell[(0,0),(0,1),(1,0)]
    rim=Set(p.+d for p in mask for d in ((0,1),(0,-1),(1,0),(-1,0)))
    basis=Effects.TrackSupport(mask,sort!(collect(setdiff(rim,mask))),0x07,0x0d,0x00)
    model=Effects.RebindTrack(basis,Effects.TrackObservation[])
    bank=Effects.RebindMemory()
    function image(active,copy=nothing;reset=false)
        frame=zeros(UInt8,15,13)
        reset && (frame[1,1:2].=4)
        for (x,y) in mask
            frame[active[2]+y+1,active[1]+x+1]=basis.primary
            isnothing(copy) || (frame[copy[2]+y+1,copy[1]+x+1]=basis.secondary)
        end
        frame
    end
    east=(4,-1,-1)
    south=(2,-1,-1)
    ret=(5,-1,-1)
    home=(1,1)
    prior=image(home)
    frames=[image((4,1)),image((7,1)),image(home;reset=true),image((1,4),(4,1);reset=true)]
    for (n,cmd) in enumerate((east,east,ret,south))
        row=Effects.RebindEvent(string(n),cmd,prior,frames[n],n>1)
        @test Effects.track_observe!(model,row)
        push!(bank.records,row)
        prior=frames[n]
    end
    bank.observed=prior
    bank.track=model
    bank,south,image
end

function stencil(proposal,frame)
    copyframe=copy(frame)
    for ((x,y),v) in proposal
        copyframe[y+1,x+1]=v
    end
    copyframe
end

function interval_bank(readings,width)
    s=Effects.GeneratedEffects()
    bank=s.sweeps
    key=Effects.Sweep(1,2,width,3,4)
    track=bank.tracks[key]=Effects.SweepTrack()
    screen=fill(UInt8(3),2,width)
    for (i,q) in pairs(readings)
        changed=copy(screen)
        changed[1,1:q].=4
        row=Effects.EffectTrial(screen,changed,(1,-1,-1),string(i),string(i-1),sum(screen.!=changed),1)
        Effects.advance_sweep!(track,key,row,i)
        push!(bank.history,row)
        screen=changed
    end
    counts=Effects.sweep_model(track,bank.history)
    lo,hi=Effects.period_interval(counts.reference,width)
    proof=(;lo,hi,phase=length(readings))
    axis=(0,0,1,0,width,3,4)
    d=(;axis,mode=:interval,q=last(readings),interval=proof,stride=1,delta=1)
    s,clock_cursor(s,s,screen,[d],5)
end

with_condition_cap(gap,roots) do native
    @testset "native projection, missing cells, refutation and quotient" begin
        c=blank_cursor(native)
        source=Paint((i,3)=>mod(i,11) for i in 0:68)
        @test bound_by_cap!(c,:example,source,copy(source))
        physical=copy(native.physical)
        @test bound_by_cap!(c,:example,source,copy(source))
        @test physical==native.physical
        missing=copy(source)
        delete!(missing,(25,3))
        @test !bound_by_cap!(c,:example,source,missing)
        changed=copy(source)
        changed[(35,3)]+=1
        @test !bound_by_cap!(c,:example,source,changed)
        @test !bound_by_cap!(c,:example,source,Paint())
        rows=[(1,1,3),(2,2,4),(3,1,3)]
        @test determined_by_cap!(c,:examples,rows,3)
        @test !determined_by_cap!(c,:examples,rows,4)
        @test !determined_by_cap!(c,:examples,[rows[2]],3)
        @test !determined_by_cap!(c,:examples,[rows...,(4,1,4)],3)
        @test !determined_by_cap!(c,:examples,NTuple{3,Int}[],3)
        @test !period_by_cap!(c,:period_next,1:2,[Set([1]),Set([1,2])])
        @test period_by_cap!(c,:period_next,1:2,[Set([1,2]),Set([2,1])])
        @test native.logical[1]>native.physical[1]>0
        @test native.physical[2]>0
    end

    @testset "new scale, pigment, position, number of members and lost evidence" begin
        for (n,count,pigment,signal) in [(3,2,4,6),(4,3,9,5),(5,2,1,8)]
            bank,cmd,image=contact_case(n,count,pigment,signal)
            source=(;anchor=bank,attached=true)
            c=condition_cursor(source,native)
            @test isnothing(condition_cursor((;anchor=bank,attached=false),native).contact)
            localcopy=private_fields(bank;contacts=nothing)
            projected_contact!(c,localcopy,image(1),cmd,image(2))
            @test c.current.active==(2+2n,2)
            @test c.current.active!=only(bank.contacts.samples).after.active
            @test startswith(last(c.notes),"contact,bound,3,")
            @test startswith(last(c.diagrams),"contact_site,")
            trace=ConditionTrace(NamedTuple[],c)
            taken=(;writes=Paint(),equalize=Effects.local_equalizer)
            held=Effects.RebindWrite[]
            Effects.contact_predict!(taken,localcopy,image(2),cmd,trace,held,(),Dict())
            @test only(trace).status==:issued
            @test only(trace).support==["3"]
            @test !isempty(held)
            @test stencil(taken.writes,image(2))==image(3)
            @test length(bank.contacts.samples)==length(bank.records)==1
            @test bank.observed==image(1)
            rejected=condition_cursor(source,native)
            projected_contact!(rejected,localcopy,image(1),cmd,image(3))
            @test isnothing(rejected.contact)
            @test occursin("misaligned",last(rejected.notes))
            damaged=image(2)
            damaged[3,3+2n]=0
            rejected=condition_cursor(source,native)
            projected_contact!(rejected,localcopy,image(1),cmd,damaged)
            @test isnothing(rejected.contact)
            @test occursin("unreadable",last(rejected.notes))
            @test length(bank.records)==1
        end
    end

    @testset "conditional trajectories never lengthen the public path" begin
        bank,cmd,image=track_case()
        source=(;anchor=bank,attached=true)
        c=condition_cursor(source,native)
        @test !isnothing(c.path)
        @test c.path.rule.periods==BitSet([2])
        localcopy=private_fields(bank;track=nothing)
        next=image((1,7),(7,1);reset=true)
        projected_track!(c,localcopy,bank.observed,cmd,next)
        @test c.path.grown
        @test c.path.pose.copies==Set([(7,1)])
        @test length(c.path.rule.current)==2
        trace=ConditionTrace(NamedTuple[],c)
        taken=(;writes=Paint(),equalize=Effects.local_equalizer)
        Effects.track_predict!(taken,localcopy,next,cmd,trace,Effects.RebindWrite[],(),Dict())
        @test only(trace).status==:issued
        @test stencil(taken.writes,next)==image((1,10),(7,1);reset=true)
        @test length(Effects.track_protocol(bank.track).current)==1
        @test length(bank.track.history)==4
        rejected=condition_cursor(source,native)
        projected_track!(rejected,localcopy,bank.observed,cmd,image((1,7);reset=true))
        @test isnothing(rejected.path)
        @test occursin("copies",last(rejected.notes))
        @test length(bank.track.history)==4
    end

    @testset "a cycle needs prior repetitions and agreement on the measured interval" begin
        c=blank_cursor(native)
        bank,clock=interval_bank([1,1,2,2,3,3],64)
        original=only(clock.runs).program
        @test original.schedule==[3,4]
        @test extend_cycles!(c,clock,bank,5)=="1,2,2,6"
        @test only(clock.runs).program.schedule==[3,4,4,5,5,6]
        @test original.schedule==[3,4]
        @test length(bank.sweeps.history)==6
        @test length(c.diagrams)==2
        short,small=interval_bank([1,1,2,2],47)
        @test isempty(extend_cycles!(c,small,short,5))
        bank,clock=interval_bank([1,1,2,2,3,3],64)
        only(clock.runs).program.schedule[2]=3
        @test isempty(extend_cycles!(c,clock,bank,5))
        @test length(c.diagrams)==2
    end
end
