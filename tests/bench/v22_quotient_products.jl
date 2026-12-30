# Compare two implementations on a fixed sequence of unranked public
# commands and receipts. No model, worker or score is shared across runs.
module Before
include(joinpath(ARGS[1],"julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
include(joinpath(@__DIR__,"v22_test_kernel.jl"))
end
module After
include(joinpath(ARGS[2],"julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
include(joinpath(@__DIR__,"v22_test_kernel.jl"))
end

engine(::Val{:before})=Before.Effects
engine(::Val{:after})=After.Effects

function run(source,worker,lines)
    E=engine(source)
    memory=E.Memory(;quotient=worker)
    frame=zeros(UInt8,0,0)
    menu=Int[]
    pending=nothing
    reports=Any[]
    totals=Dict{Symbol,Int}()
    function record(counts)
        for (k,v) in counts
            totals[k]=get(totals,k,0)+v
        end
    end
    for line in lines
        f=split(line)
        if f[1]=="reset"
            record(memory.quotient.counts)
            memory=E.Memory(;quotient=worker)
        elseif f[1]=="issue"
            pending=Tuple(parse.(Int,f[3:5]))
            @assert pending[1] in menu
            report=E.quotient_forecast(memory,frame,pending)
            if isnothing(report)
                push!(reports,nothing)
            else
                push!(reports,(length(report.candidates),length(report.confirmed),report.conflict,
                    report.admitted,report.edits,report.reads,
                    [(p.scope,p.sites,p.observed,p.value,length(p.candidates),p.sensitive,p.invented,p.distinctions) for p in report.members]))
            end
        else
            @assert f[1]=="receipt"
            h,w=parse.(Int,f[4:5])
            frames=[permutedims(part) for part in eachslice(reshape(hex2bytes(f[7]),w,h,:),dims=3)]
            if f[3]=="1"
                event=parse(Int,f[2])
                change=E.concrete(string(event),string(event-1),pending,frame,frames)
                E.learn_quotient!(memory,change,frame;menu,index_response=false)
                memory.previous=change
            else
                E.boundary!(memory)
            end
            pending=nothing
            menu=parse.(Int,f[8:end])
            frame=last(frames)
        end
    end
    record(memory.quotient.counts)
    reports,totals
end

function sample(variant,lines,round)
    runner=variant==:before ? Before : After
    runner.with_test_kernel(ARGS[3]) do worker
        GC.gc(true)
        obs=@timed run(Val(variant),worker,lines)
        reports,counts=obs.value
        work=[pop!(counts,k,0) for k in (:joint_blocks,:unsupported_programs,:shared_programs,
               :retained_blocks,:retained_options,:decoded_vectors,:decoded_options,
               :port_products,:port_bindings,:port_previously_confirmed,:port_witnesses,
               :port_nodes_constructed,:port_edges_constructed)]
        println(round," ",variant," ",length(reports)," ",obs.time," ",obs.bytes," ",
            counts[:operator_fits]," ",counts[:proof_diagrams]," ",join(work,' '))
        flush(stdout)
        reports,counts
    end
end

function main()
    lines=readlines(ARGS[4])
    for round in 0:parse(Int,ARGS[5])
        first,second=iseven(round) ? (:before,:after) : (:after,:before)
        left=sample(first,lines,round)
        right=sample(second,lines,round)
        @assert left==right
        println("equal ",round)
        flush(stdout)
    end
end
main()
