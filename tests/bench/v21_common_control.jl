# The fixture chooses learning cutoffs only. All roles, marked contents,
# footprints, relative directions and control sequences come from the solver.
using TddESCat, SHA, JSON
const T=TddESCat
const G=T.CommonControl
const A=T.AdjacentEffects
include("v21_common_history.jl")

function full_search(model,question,frame)
    initial=UInt8[A.pixel(frame,p) for p in model.sites]
    queue=[initial]
    seen=Set(queue)
    parents=[(0,0)]
    pulls=[invperm(m.move) for m in model.maps]
    expanded=generated=0
    for (head,state) in enumerate(queue)
        if all(i->state[i]==question.color,question.targets)
            path=Int[]
            while head!=1
                head,i=parents[head]
                push!(path,i)
            end
            return (;path=reverse!(path),states=length(seen),expanded,generated,
                state_bytes=sizeof(eltype(initial))*length(initial)*length(seen))
        end
        expanded+=1
        for (i,pull) in pairs(pulls)
            next=state[pull]
            generated+=1
            next in seen && continue
            push!(seen,next)
            push!(queue,next)
            push!(parents,(head,i))
        end
    end
    error("target unreachable")
end

function measure_search(f)
    trials=NamedTuple[]
    final=nothing
    for i in 1:4
        GC.gc()
        result=@timed Base.invokelatest(f)
        push!(trials,(;result.time,result.bytes,result.gctime,compile=result.compile_time,
            recompile=result.recompile_time))
        isnothing(final) || final==result.value || error("nondeterministic search")
        final=result.value
    end
    (;result=final,trials)
end

function advance(history,model,frame,question,path;series=A.residual_series(history,model))
    steps=A.freeze_path(history,model,frame,path;residual=series)
    values=[A.pixel(frame,p) for p in model.sites]
    expected=question.start
    trace=Vector{Int}[]
    for (key,step) in zip(path,steps)
        move=model.maps[key].move
        values=values[invperm(move)]
        expected=sort!(move[expected])
        expected==findall(==(question.color),values) && values==step.values ||
            error("projection disagrees with independent composition")
        push!(trace,expected)
    end
    (;path,steps,trace,goal=last(trace)==question.targets)
end

function freeze_stage(prefix,worker;reset=false)
    history=prefix.history
    reference=reset ? first(history.events).frame : prefix.frame
    menu=last(history.events).menu
    model=A.common_model(history,reference,menu)
    targets=G.goals(history,model,reference)
    question=first(targets)
    series=A.residual_series(history,model)
    reset && (series=A.rewind_residual(series))
    before=reset ? first(history.events).change.before : last(history.events).change.event
    timed=@timed G.plan_for_question(history,model,reference,menu,question,before,worker;residual=series)
    p=timed.value
    p.status==:offered && p.backend.status==:completed || error("worker did not confirm plan")
    plan=p.plan
    timeline=advance(history,model,reference,question,plan.path;series)
    @assert timeline.goal && timeline.steps==plan.steps && timeline.trace==plan.trace
    result=(;before,reset,menu,model.sites,model.members,question,plan.bindings,plan.moves,
        reference=copy(vec(reference)),extent=size(reference),p.report,p.backend,p.debate,plan.id,plan.purpose,
        plan.answer,plan.projection,
        timing=(;timed.time,timed.bytes,compile=timed.compile_time),timeline...)
    (;result,model,question,series,reference)
end

function main(file,output,binary)
    mkdir(output)
    first_read=@timed load_history(file,4)
    second_read=@timed load_history(file,36)
    first_prefix,second=first_read.value,second_read.value
    model,frame=second.model,second.frame
    question=only(G.goals(second.history,model,frame))
    abstracted=measure_search(()->G.answer_path(model,question))
    full=measure_search(()->full_search(model,question,frame))
    @assert full.result.path==abstracted.result.path
    @assert (full.result.states,full.result.expanded,full.result.generated)==(173715,66461,199383)
    @assert (abstracted.result.states,abstracted.result.expanded,abstracted.result.generated)==(106,76,228)
    maintained=[(;x.time,x.bytes,compile=x.compile_time) for x in (first_read,second_read)]
    costs=(;full,abstracted,maintained)
    write(joinpath(output,"search.json"),JSON.json(costs))
    worker=T.ComputeWorker(Cmd([binary]))
    try
        T.declare_compute_backend!(worker,"factor_kernel","atddc",["common_experiment"])
        stages=Dict{String,Any}()
        for (name,prefix) in (("initial",first_prefix),("joint",second))
            stages[name]=freeze_stage(prefix,worker).result
            stages[name*"_rebound"]=freeze_stage(prefix,worker;reset=true).result
        end
        @assert length(stages["initial_rebound"].steps)+length(stages["joint_rebound"].steps)==20
        joint=stages["joint"]
        probes=NamedTuple[]
        function trial(kind,name,path)
            forecast=advance(second.history,model,frame,question,path)
            push!(probes,(;kind,name,forecast...))
        end
        base=joint.path
        trial(:goal,"selected",base)
        trial(:without_holding,"without-holding",joint.purpose.baseline)
        trial(:repeat,"repeat",fill(first(base),13))
        for i in eachindex(model.rules),j in eachindex(model.rules)
            i==j && continue
            trial(:pair,"pair-$i-$j",[i,j])
        end
        for i in 1:length(base)-1
            base[i]==base[i+1] && continue
            swapped=copy(base)
            swapped[i],swapped[i+1]=swapped[i+1],swapped[i]
            trial(:swap,"swap-$i-$(i+1)",swapped)
        end
        alternatives=filter(!=(first(base)),eachindex(model.rules))
        difference(i)=count(k->joint.bindings[i][k]!=joint.bindings[first(base)][k],1:3)
        minimum_change=minimum(difference,alternatives)
        for j in alternatives
            difference(j)==minimum_change || continue
            trial(:one_binding,"replace-first-$j",[j;base[2:end]])
        end
        report=(;source=bytes2hex(open(sha256,file)),binary=bytes2hex(open(sha256,binary)),stages,probes)
        frozen=joinpath(output,"committed.json")
        write(frozen,JSON.json(report))
        println(JSON.json((;frozen=bytes2hex(open(sha256,frozen)),worker=worker.generation,
            requests=worker.request_id,tests=length(probes),costs)))
    finally
        close(worker)
    end
end

abspath(PROGRAM_FILE)==(@__FILE__) && main(ARGS...)
