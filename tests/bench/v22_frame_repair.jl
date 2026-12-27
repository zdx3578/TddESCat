# Independent paired experiment. Pre-action frames and previous labels only.
# julia --project=julia/TddESCat tests/bench/v22_frame_repair.jl KERNEL PANEL NEW_OUTPUT
using JSON
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
const E=Effects
include(joinpath(@__DIR__,"v22_test_kernel.jl"))

function learn(learning,frames,answers)
    inputs=[(;frame) for frame in frames]
    n=length(inputs)
    axes=E.QuotientAxis[]
    E.invent_quotient_axes!(axes,inputs,answers,learning)
    columns=[axis.column for axis in axes]
    conflict=E.quotient_conflict(columns,answers)
    blocks=NamedTuple[]
    conflict==(0,0) || return (;blocks,conflict,roots=length(axes))
    search=E.partition_search(learning.worker,columns,answers)
    active=E.quotient_roots(search)
    alternatives=Dict{Int,Vector{E.QuotientAxis}}()
    images=Dict{Vector{Int},Vector{Vector{Int}}}()
    for i in active
        children=E.coarsen_quotient_axis(axes[i],inputs,[answers],images)
        isempty(children) || (alternatives[i]=children)
    end
    E.quotient_products!(learning,axes,alternatives,answers,search,active;fit=true) do product,attach
        joint=E.joint_column((first(options)[3].column for options in product),n)
        proof=E.quotient_factor!(learning.worker,[joint],answers)
        @assert proof.witness==(0,0) && proof.table[proof.classes]==answers
        # Retain executables, including the separate concrete-to-class maps.
        reads=[[attach(o)[3] for o in group] for group in product]
        classes=Vector{Int}[findall(==(c),proof.classes) for c in eachindex(proof.table)]
        push!(blocks,(;reads,classes,proof))
    end
    (;blocks,conflict,roots=length(axes))
end

# Every assignment that binds to an observed class counts exactly once.
# Sum products rather than enumerating all programs. Insufficient support
# remains visible even if a different alias makes a successful prediction.
function agreement(model,frame)
    domains=Dict{Int,BigInt}()
    unbound=big(0)
    for block in model.blocks
        sizes=prod(group->big(length(group)),block.reads;init=big(1))
        unbound+=sizes
        values=[[E.quotient_read((;frame),axis.program) for axis in group] for group in block.reads]
        for (j,indices) in enumerate(block.classes)
            length(indices)>=2 || continue
            i=first(indices)
            count=big(1)
            for (options,inputs) in zip(block.reads,values)
                count*=sum(v!==nothing && v==axis.values[i] for (axis,v) in zip(options,inputs))
            end
            iszero(count) && continue
            unbound-=count
            label=block.proof.table[j]
            domains[label]=get(domains,label,0)+count
        end
    end
    @assert unbound>=0
    opinion=length(domains)==1 && iszero(unbound) ? only(keys(domains)) : nothing
    (;opinion,unbound=string(unbound),votes=Dict(string(k)=>string(n) for (k,n) in domains),conflict=length(domains)>1)
end

function screen(row)
    rows=row["frame"]
    width=length(first(rows))
    @assert all(length(r)==width for r in rows)
    UInt8[rows[y][x] for y in eachindex(rows), x in 1:width]
end

function run(worker,source)
    rows=source["rows"]
    initial=first(rows)
    @assert allunique(r["step"] for r in rows) && issorted([r["step"] for r in rows])
    @assert all(r["programs"]==initial["programs"] && r["probe"]==initial["probe"] for r in rows)
    learning=E.QuotientLearning(worker)
    frames=Matrix{UInt8}[]
    labels=Int[]
    history=Dict{Matrix{UInt8},Int}()
    observations=NamedTuple[]
    model=nothing
    cutoff=nothing
    for row in rows
        frame=screen(row)
        seen=haskey(history,frame)
        mode=isnothing(model) ? "training" : seen ? "repeat" : "new"
        answer=isnothing(model) ? nothing : agreement(model,frame)
        # The only consultation of this row's observation is after prediction.
        label=row["complete"]["probe"] ? 2 : 1
        push!(observations,(;step=row["step"],mode,seen,answer,label,before=row["before"],arms=row["arms"]))
        if isnothing(model)
            seen && history[frame]!=label && error("Identical start refutes a frame-only law")
            if !seen
                push!(frames,frame)
                push!(labels,label)
                if all(count(==(x),labels)>=2 for x in (1,2))
                    model=learn(learning,frames,labels)
                    cutoff=row["step"]
                end
            end
        end
        history[frame]=label
    end
    isnothing(model) && error("Insufficient paired examples")
    held=filter(x->x.mode=="new",observations)
    (;game=source["game"],seal=source["seal"],cutoff,training=length(labels),distinct=length(history),
        models=[(;programs=[[a.program for a in family] for family in b.reads],b.proof) for b in model.blocks],
        model.roots,model.conflict,observations,learning.counts,
        fresh=length(held),correct=count(x->x.label==x.answer.opinion,held),
        unknown=count(x->isnothing(x.answer.opinion),held),unconditional=count(x->x.label==2,held))
end

function main(args)
    config,panel,out=args
    ispath(out) && error("Output already exists")
    with_test_kernel(config) do worker
        report=run(worker,JSON.parse(read(panel,String)))
        write(out,JSON.json(report))
        println((;report.cutoff,report.training,report.distinct,report.roots,blocks=length(report.models),
            report.fresh,report.correct,report.unknown,report.unconditional))
    end
end
abspath(PROGRAM_FILE)==(@__FILE__) && main(ARGS)
