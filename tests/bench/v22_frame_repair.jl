# Independent paired experiment. Pre-action frames and previous labels only.
# julia --project=julia/TddESCat tests/bench/v22_frame_repair.jl KERNEL PANEL NEW_OUTPUT [TARGET]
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
function agreement(model,frame;shift=nothing)
    function readout(program)
        isnothing(shift) && return E.quotient_read((;frame),program)
        program[1:2]==(:public_cell,:at) || throw(ArgumentError("non-cell transfer"))
        i=CartesianIndices(frame)[program[3]]
        # Evaluate the same map chain on the translated public site.
        # Missing or out-of-frame values remain unknown, including at edges.
        translated=(:relative_cell,:member,(i[2]-1,i[1]-1),program[4:end]...)
        E.quotient_read((;frame,center=shift,count=1),translated)
    end
    domains=Dict{Int,BigInt}()
    unbound=big(0)
    for block in model.blocks
        sizes=prod(group->big(length(group)),block.reads;init=big(1))
        unbound+=sizes
        values=[[readout(axis.program) for axis in group] for group in block.reads]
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

function paired_rows(source)
    rows=source["rows"]
    steps=[r["step"] for r in rows]
    !isempty(steps) && issorted(steps) && allunique(steps) ||
        throw(ArgumentError("expected distinct, ordered paired steps"))
    rows
end

function run(worker,source;freeze=false)
    rows=paired_rows(source)
    initial=first(rows)
    learning=E.QuotientLearning(worker)
    frames=Matrix{UInt8}[]
    labels=Int[]
    history=Dict{Matrix{UInt8},Int}()
    observations=NamedTuple[]
    model=nothing
    cutoff=nothing
    for row in rows
        row["programs"]==initial["programs"] && row["probe"]==initial["probe"] ||
            throw(ArgumentError("changed training task"))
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
                    freeze && return (;model,cutoff,training=length(labels))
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

# Geometry is determined by the complete, pre-issued obligation. No
# training identifier, endpoint or winning hypothesis may choose an offset.
function repair_shape(row,frame)
    owners=String[]
    vertices=Set{Tuple{Int,Int}}()
    roles=Tuple[]
    for p in row["programs"]
        name=String(p["definition"])
        !isempty(name) && name ∉ owners || throw(ArgumentError("duplicate role"))
        push!(owners,name)
        sites=Tuple{Int,Int}[]
        for (x,y,_) in p["cells"]
            checkbounds(Bool,frame,y+1,x+1) && frame[y+1,x+1]==p["old"] &&
                !in!((x,y),vertices) || throw(ArgumentError("invalid source member"))
            push!(sites,(x,y))
        end
        !isempty(sites) || throw(ArgumentError("empty role"))
        phase=p["phase"]
        push!(roles,(phase["kind"],something(phase["index"],-1),p["old"],p["value"],sort!(sites)))
    end
    !isempty(vertices) || throw(ArgumentError("missing members"))
    anchor=(minimum(first,vertices),minimum(last,vertices))
    geometry=[(kind,i,old,new,[pt .- anchor for pt in sites]) for (kind,i,old,new,sites) in roles]
    order=sortperm(geometry)
    (;anchor,geometry=geometry[order],owners=owners[order])
end

function transfer_repair(worker,source,target)
    source["seal"]!=target["seal"] && source["game"]==target["game"] ||
        throw(ArgumentError("expected separate paired attempts in the same game"))
    rows=paired_rows(target)
    firstrow=first(paired_rows(source))
    original=screen(firstrow)
    ref=repair_shape(firstrow,original)
    frozen=run(worker,source;freeze=true)
    src=Set(screen(r) for r in source["rows"])
    seen=Set{Matrix{UInt8}}()
    observations=NamedTuple[]
    for row in rows
        frame=screen(row)
        shape=repair_shape(row,frame)
        size(frame)==size(original) && shape.geometry==ref.geometry && row["probe"]==firstrow["probe"] ||
            throw(ArgumentError("different obligation"))
        shift=shape.anchor .- ref.anchor
        raw=agreement(frozen.model,frame)
        moved=agreement(frozen.model,frame;shift)
        consensus=raw.opinion===moved.opinion ? raw.opinion : nothing
        mode=frame in src ? "source" : frame in seen ? "repeat" : "new"
        push!(seen,frame)
        # A target label is consulted only after binding and both predictions.
        label=row["complete"]["probe"] ? 2 : 1
        push!(observations,(;step=row["step"],before=row["before"],arms=row["arms"],mode,shift,
            shape.owners,raw,moved,consensus,label))
    end
    fresh=filter(r->r.mode=="new",observations)
    summary=Dict{String,NamedTuple}()
    for field in (:raw,:moved,:consensus)
        responses=[field==:consensus ? r.consensus : getproperty(r,field).opinion for r in fresh]
        right=sum(a===r.label for (a,r) in zip(responses,fresh);init=0)
        unknown=count(isnothing,responses)
        summary[string(field)]=(;right,unknown,wrong=length(fresh)-right-unknown)
    end
    (;source=source["seal"],target=target["seal"],game=source["game"],ref.owners,
        frozen.cutoff,frozen.training,roots=frozen.model.roots,fresh=length(fresh),summary,observations)
end

function main(args)
    length(args) in (3,4) || error("expected KERNEL SOURCE NEW_OUTPUT [TARGET]")
    config,panel,out=args
    ispath(out) && error("Output already exists")
    with_test_kernel(config) do worker
        source=JSON.parse(read(panel,String))
        if length(args)==4
            report=transfer_repair(worker,source,JSON.parse(read(args[4],String)))
            write(out,JSON.json(report))
            println((;report.cutoff,report.training,report.roots,report.fresh,report.summary))
            return
        end
        report=run(worker,source)
        write(out,JSON.json(report))
        println((;report.cutoff,report.training,report.distinct,report.roots,blocks=length(report.models),
            report.fresh,report.correct,report.unknown,report.unconditional))
    end
end
abspath(PROGRAM_FILE)==(@__FILE__) && main(ARGS)
