# No SDK, later claims, expected answers or caller outcomes in this worker.
include(joinpath(@__DIR__,"../../julia/TddESCat/src/BranchRevisions.jl"))
include(joinpath(@__DIR__,"../../julia/TddESCat/src/BranchClosure.jl"))
const B=BranchRevisions
const C=BranchClosure
const T=B.T
const MODES=(:direct,:old,:fixed,:trained,:local,:learned,:adaptive)
const Image=Vector{UInt8}
struct Task
    rows::Vector{Vector{Int}}
    targets::Vector{Int}
    ports::Vector{Int}
    images::Vector{Image}
end
struct Example
    task::Task
    row::Vector{Int}
    image::Image
    actual::Int
    role::String
    roots::Vector{String}
end
struct Question
    task::Int
    row::Vector{Int}
    image::Image
end
struct Record
    tasks::Vector{Task}
    queries::Vector{Question}
end
function decode(t,pictures)
    Set(keys(t))==Set(("rows","labels","old","raw")) || error("Unbound historical task")
    Task([Int.(r) for r in t["rows"]],Int.(t["labels"]),Int.(t["old"]),[pictures[n] for n in t["raw"]])
end
function decode_all(data)
    screens=[hex2bytes(s) for s in data["pictures"]]
    all(f->length(f)==4096,screens) || error("Partial screen")
    teachers=Example[Example(decode(t["example"],screens),Int.(t["row"]),screens[t["image"]],
                             t["actual"],t["role"],String.(t["roots"])) for t in data["teachers"]]
    length(teachers)==2 || error("Unregistered examples")
    records=Record[]
    for group in data["sets"]
        tasks=Task[decode(t,screens) for t in group["tasks"]]
        qs=Question[]
        for q in group["queries"]
            Set(keys(q))==Set(("case","row","image")) || error("Unlicensed input")
            push!(qs,Question(q["case"],Int.(q["row"]),screens[q["image"]]))
        end
        push!(records,Record(tasks,qs))
    end
    teachers,records
end
function attach(t)
    b=B.refine(t.rows,t.targets,t.ports,t.images)
    isnothing(b) && error("Cannot separate payment rows")
    b
end
function filtered(t;work=nothing)
    b=C.refine_pair(t.rows,t.targets,t.ports,t.images;work)
    isnothing(b) && error("Missing filtered binding")
    b
end
function induce(examples,construct=attach)
    proposals=map(examples) do w
        terms=B.learn(construct(w.task),w.row,w.image,w.actual)
        (;terms,w.role,w.roots)
    end
    rule=B.induce(proposals...)
    isnothing(rule) && error("Insufficient support")
    first(rule.program)
end

# Strong eager comparison with no order search, marginal value sets,
# stopping rules, induction, or look-ahead.
struct Eager
    pair::NTuple{2,Int}
    marginal::NTuple{2,C.Fibre}
    cells::Dict{NTuple{3,Int},Int}
end
function compile_eager(b)
    d=Eager(Tuple(b.fields),(C.Fibre(),C.Fibre()),Dict{NTuple{3,Int},Int}())
    for (r,f,y) in zip(b.rows,b.raw,b.labels)
        h=first(r)
        u,v=map(p->B.lookup(r,f,p),d.pair)
        -1 ∉ (h,u,v) && get!(d.cells,(h,u,v),y)==y || error("Conflicting training cell")
        for (i,k) in enumerate((u,v))
            get!(d.marginal[i],(h,k),y)==y || (d.marginal[i][h,k]=nothing)
        end
    end
    d
end
function full(d,r,f)
    h=first(r)
    x,z=map(p->B.lookup(r,f,p),d.pair)
    a=get(d.marginal[1],(h,x),nothing)
    b=get(d.marginal[2],(h,z),nothing)
    if !isnothing(a)
        return !isnothing(b) && a!=b ? nothing : a
    end
    isnothing(b) ? get(d.cells,(h,x,z),nothing) : b
end
function compute(data,examples,mode,construct=attach)
    initial=mode in (:adaptive,:learned) ? induce(examples,construct) : mode===:fixed ? 2 : 1
    result=Vector{Vector{Tuple{Union{Nothing,Int},Int,Int,Int}}}()
    for record in data
        rows=Tuple{Union{Nothing,Int},Int,Int,Int}[]
        sizehint!(rows,length(record.queries))
        if mode===:direct
            direct=Eager[compile_eager(construct(t)) for t in record.tasks]
            for q in record.queries
                d=direct[q.task]
                push!(rows,(full(d,q.row,q.image),1,2,1))
            end
        else
            models=C.PairTable[C.compile_pair(construct(t)) for t in record.tasks]
            orders=mode in (:trained,:local) ? C.trained.(models) : fill(initial,length(models))
            for q in record.queries
                i=orders[q.task]
                outcome=C.query(models[q.task],q.row,q.image,i;adaptive=mode in (:adaptive,:local))
                orders[q.task]=outcome.next
                push!(rows,(outcome.value,i,length(outcome.read),outcome.next))
            end
        end
        push!(result,rows)
    end
    result
end
function benchmark(data,examples)
    expected=Dict(mode=>compute(data,examples,mode) for mode in MODES)
    for group in values(expected)
        first.(vcat(group...))==first.(vcat(expected[:direct]...)) || error("Different closure")
    end
    cost=Dict(mode=>Int[] for mode in MODES)
    allocations=Dict(mode=>Int[] for mode in MODES)
    for offset in 1:length(MODES)
        for i in 1:length(MODES)
            mode=MODES[mod1(i+offset,length(MODES))]
            # All record tables, order and field bindings are reconstructed each time.
            metrics=@timed compute(data,examples,mode)
            push!(cost[mode],round(Int,metrics.time*1e9))
            push!(allocations[mode],metrics.bytes)
            metrics.value==expected[mode] || error("Unstable outcome")
        end
    end
    (;answers=expected,cost,allocations)
end
function inspect_tasks(tasks)
    work=C.FilterWork()
    for t in tasks
        first=attach(t)
        second=filtered(t;work)
        first.fields==second.fields && first.labels==second.labels && first.rows==second.rows &&
            first.raw==second.raw || error("Filtering changed a task")
    end
    work.accepted==length(tasks) && work.tables+work.skipped==work.tried ||
        error("Incomplete filter counts")
    (;work.tried,work.skipped,work.tables,work.accepted,work.screen,work.visits)
end
function paired(data,examples)
    expected=Dict(mode=>compute(data,examples,mode) for mode in MODES)
    for m in MODES
        expected[m]==compute(data,examples,m,filtered) || error("Different field or order")
    end
    function timings()
        Dict(m=>Int[] for m in MODES)
    end
    cost=(timings(),timings())
    allocations=(timings(),timings())
    # Alternate both implementations in adjacent slots; rotate the first
    # workload to avoid allocating every cold or GC-heavy run to one order.
    for offset in 1:2length(MODES)
        for i in 1:length(MODES)
            mode=MODES[mod1(i+offset,length(MODES))]
            for j in (offset>length(MODES) ? (2,1) : (1,2))
                metrics=j==1 ? (@timed compute(data,examples,mode)) :
                    (@timed compute(data,examples,mode,filtered))
                metrics.value==expected[mode] || error("Different measured result")
                push!(cost[j][mode],round(Int,metrics.time*1e9))
                push!(allocations[j][mode],metrics.bytes)
            end
        end
    end
    (;answers=expected,cost=cost[2],allocations=allocations[2],prior=(;cost=cost[1],allocations=allocations[1]),
      work=inspect_tasks(vcat([r.tasks for r in data]...)))
end
length(ARGS)==1 || (length(ARGS)==2 && ARGS[2]=="--prune") || error("Unknown study")
data=T.parse_json(read(first(ARGS),String))
examples,records=decode_all(data)
out=length(ARGS)==1 ?
    (;order=induce(examples),prefix=benchmark(records[1:1],examples),new=benchmark(records[2:end],examples)) :
    (;order=induce(examples,filtered),prefix=paired(records[1:1],examples),new=paired(records[2:end],examples),
      teachers=inspect_tasks([w.task for w in examples]))
println(stdout,T.JSON.json(out))
