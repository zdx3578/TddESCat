# Pipe a single 50-command stream from v22_pair_capture.py. Reconstruct
# the pre-command rule set, then compare every binding against a scalar
# intersection independent of the shared row masks.
include(abspath(ARGS[1],"julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
const E=Effects
include(abspath(ARGS[1],"tests/bench/v22_test_kernel.jl"))
function direct_binding(rule,input)
    values=Any[]
    indices=collect(eachindex(rule.proof.classes))
    for axis in rule.axes
        value=E.quotient_read(input,axis.program)
        isnothing(value) && return nothing
        push!(values,value)
        filter!(index->axis.values[index]==value,indices)
        length(indices)>=2 || return nothing
    end
    length(indices)>=2 || return nothing
    index=first(indices)
    index in rule.unresolved && return nothing
    any(position->rule.kinds[position]==input.command[1],indices) || return nothing
    group=rule.proof.classes[index]
    answer=rule.answers[rule.proof.table[group]]
    identity=E.quotient_identity(E.quotient_scope(input),rule,values,answer)
    (;identity,answer,support=length(indices),representative=index)
end
const batch=Tuple{Int,Vector{E.QuotientRule},E.QuotientInput}[]
function run(worker)
    m=E.Memory(;quotient=worker)
    frame=zeros(UInt8,0,0);menu=Int[]
    pending=nothing
    step=0
    for line in eachline(stdin)
        f=split(line)
        if f[1]=="reset"
            m=E.Memory(;quotient=worker)
        elseif f[1]=="issue"
            step=parse(Int,f[2])
            pending=Tuple(parse.(Int,f[3:5]))
            @assert pending[1] in menu
            if !isnothing(m.previous) && pending[1]!=7
                input=E.quotient_input(m.previous,frame,pending)
                rules=get(m.quotient.rules,E.quotient_scope(input),nothing)
                if !isnothing(rules) && !isempty(rules)
                    push!(batch,(step,rules,input))
                end
            end
            E.quotient_forecast(m,frame,pending)
        else
            @assert f[1]=="receipt"
            h,w=parse.(Int,f[4:5])
            frames=[permutedims(part) for part in eachslice(reshape(hex2bytes(f[7]),w,h,:),dims=3)]
            if f[3]=="1"
                event=parse(Int,f[2])
                change=E.concrete(string(event),string(event-1),pending,frame,frames)
                E.learn_quotient!(m,change,frame;menu,index_response=false)
                m.previous=change
            else
                E.boundary!(m)
            end
            pending=nothing
            menu=parse.(Int,f[8:end])
            frame=last(frames)
        end
    end
    @assert step==50
    @assert !isempty(batch) && isnothing(pending)
end

with_test_kernel(run,ARGS[2])
function test(obs,::Val{shared}) where shared
    out=Any[]
    for (_,rules,input) in obs
        scan=shared ? E.QuotientBindingScan(input) : nothing
        for rule in rules
            binding=shared ? E.bind_quotient(rule,scan) : direct_binding(rule,input)
            push!(out,binding)
        end
    end
    out
end
function compare()
    ref=test(batch,Val(false))
    @assert isequal(ref,test(batch,Val(true)))
    for (step,rules,input) in batch
        scan=E.QuotientBindingScan(input)
        foreach(r->E.bind_quotient(r,scan),rules)
        println("cases ",step," ",length(rules)," ",sum(length(r.axes) for r in rules)," ",length(scan.reads)," ",sum(length(a) for a in keys(scan.reads);init=0))
    end
    for step in 0:parse(Int,ARGS[3])
        for shared in (iseven(step) ? (false,true) : (true,false))
            GC.gc()
            value=@timed test(batch,Val(shared))
            println("timed ",step," ",Int(shared)," ",value.time," ",value.bytes," ",value.compile_time," ",length(value.value))
            @assert isequal(value.value,ref)
            flush(stdout)
        end
    end
end
compare()
