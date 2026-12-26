# Strict prefix boundary. Receive a pre-action observation, emit all
# proposed services, then (and only then) receive the fixed action and
# ordered public frames. No game name or progress is read.
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
include(joinpath(@__DIR__,"v22_test_kernel.jl"))
const A=Effects
read_image()=permutedims(reshape(hex2bytes(readline()),64,64))
enumerate_roles(worker,patterns,frame;fixed)=A.rebind_roles(worker,patterns,frame)
function drive(worker)
    bind=if ARGS[2]=="dense"
        enumerate_roles
    elseif ARGS[2] in ("restricted","fresh")
        A.rebind_roles
    else
        error("invalid visibility comparison")
    end
    history=A.ResponseIndex()
    previous=0
    prior=nothing
    trials=Dict{A.Command,Int}()
    last_event="start"
    step=0
    while !eof(stdin)
        line=readline()
        line=="end" && return
        step+=1
        values=parse.(Int,split(line))
        menu=values[2:end]
        if first(values)==1
            history=A.ResponseIndex()
            empty!(trials)
            previous=0
            prior=nothing
            last_event="start-$step"
        end
        image=read_image()
        isnothing(prior) || image==prior || error("crossed public frame")
        ARGS[2]=="restricted" || (history.work=A.ProjectionWork())
        start=time_ns()
        seq=worker.sequence; sent=worker.sent; received=worker.received
        plan=A.propose_roles(worker,history,image,menu,trials;previous,bind)
        elapsed=time_ns()-start
        work=history.work
        if !isnothing(plan.projection)
            sample=plan.projection
            plan.counts[:projection_queries]=work.queries
            plan.counts[:projection_executed]=work.executed
            plan.counts[:projection_coordinates]=work.prior_tests
            plan.counts[:projection_needed]=work.tested
            plan.counts[:predicted]=Int(!isnothing(sample.outcome))
            plan.counts[:avoided]=isnothing(sample.outcome) ? 0 : sample.outcome.avoided
            plan.counts[:confirmed]=Int(!isnothing(sample.outcome) && sample.outcome.status==:reused)
        end
        fields=(:definitions,:possible_origins,:anchor_postings,:tested_members,
                :bound_examples,:fits,:preimages,:ambiguous,:no_contrast,:incompatible,:projection_queries,:projection_executed,
                :projection_coordinates,:projection_needed,:predicted,:avoided,:confirmed)
        println(join((step,length(plan.offers),elapsed,worker.sequence-seq,worker.sent-sent,
            worker.received-received,(get(plan.counts,k,0) for k in fields)...),' '))
        for offer in plan.offers
            rival=A.role_opponent(offer,first(offer.negative))
            print(join((offer.command...,rival...,Int(offer.experiment==:local_repeat),
                Int(offer.basis==:translated),Int(:offsets in offer.role.axes),
                length(offer.positive),length(offer.negative),length(offer.targets)),' '))
            for edit in offer.targets
                print(" ",join(edit,' '))
            end
            println()
        end
        flush(stdout)
        a,x,y,n=parse.(Int,split(readline()))
        a in menu || error("unavailable action")
        if n==0
            previous=0
            prior=nothing
            last_event="gap-$step"
            continue
        end
        frames=[read_image() for _ in 1:n]
        command=(a,x,y)
        change=A.concrete(string(step),last_event,command,image,frames)
        A.register_response!(worker,history,change,image;menu)
        trials[command]=get(trials,command,0)+1
        previous=a
        last_event=change.event
        prior=last(frames)
    end
    error("truncated public stream")
end
with_test_kernel(drive,ARGS[1])
