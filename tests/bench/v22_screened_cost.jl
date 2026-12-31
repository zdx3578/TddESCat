# Timing decomposition only. Use the outcome ledger checked separately
# by v22_screened_transfer.py; no result from this file feeds learning.
module ScreenedCost
using TddESCat
const T=TddESCat
const D=T.FactorUses.FiniteDiscovery

function prepare(row,p)
    word=String[p["word"]...]
    x=p["eliminate"]
    eliminate=(;slot=x["slot"],left=x["left"],right=x["right"])
    program=(;role=p["role"],port=p["port"],goal=p["goal"],word,passes=p["passes"],
        code=D.recipes(word),eliminate)
    T.semantic_hash(program)==T.semantic_hash(p) || error("Changed program")
    packet=row["packet"]
    orders=[(;axis=o["axis"],sign=o["sign"],roles=[[Tuple(Int.(r)) for r in rs]
        for rs in o["roles"]]) for o in packet["answer"]["certificate"]["orders"]]
    values=Int[packet["counts"]...]
    engine=D.bounds!(D.accelerator(program),values,orders)
    expected=packet["usage"]["projection"]["minimum"]
    (;program,orders,values,engine,expected)
end

@noinline function compute(cases,::Val{build},::Val{screened}) where {build,screened}
    total=0
    for c in cases
        e=build ? D.bounds!(D.accelerator(c.program),c.values,c.orders) : c.engine
        rule=c.program.eliminate
        result=screened ? D.screened_bound(rule,e.rows,e.word) : D.derived_bound(rule,e.rows,e.word)
        result.minimum==c.expected || error("Unexpected radius")
        total+=result.minimum
    end
    total
end

function run(path,repeats)
    methods=Dict()
    samples=NamedTuple[]
    for line in eachline(path)
        row=T.parse_json(line)
        result=row["result"]
        packet=row["packet"]
        usage=packet["usage"]
        if result["first"] && !isnothing(usage) && haskey(usage,"projection") &&
                usage["projection"]["minimum"]>0
            push!(samples,prepare(row,methods[packet["used"]]))
        end
        method=result["learned"]
        isnothing(method) || (methods[method["seal"]]=method["program"])
    end
    cases=typeof(first(samples))[samples...]
    expected=sum(c->c.expected,cases)
    for build in (false,true), screened in (false,true,true,false)
        args=(cases,Val(build),Val(screened))
        compute(args...)==expected || error("Bad warmup")
        run=@timed sum(_->compute(args...),1:repeats)
        run.value==expected*repeats || error("Omitted occurrence")
        println(T.JSON.json((;build,screened,repeats,events=length(cases),seconds=run.time,
            gc=run.gctime,compile=run.compile_time,allocated=run.bytes)))
    end
end
run(only(ARGS),64)
end
