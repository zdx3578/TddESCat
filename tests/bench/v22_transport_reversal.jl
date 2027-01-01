module ReversalTrial
include("v22_finite_transports.jl")
using .FiniteTrial: support, sites, F, JSON, TddESCat
const V=TddESCat.TransportReversal
command(t)=Tuple(Int.(t["command"]))

function solve(item,programs)
    shape=Tuple(Int.(item["shape"]))
    mark=Int(item["mark"])
    rows=F.Trial[F.Trial(String(r["event"]),command(r),shape,mark,support(r["before"],shape),
                         support(r["after"],shape)) for r in item["rows"]]
    result=V.ask(rows,command(item),Int.(item["menu"]),support(item["origin"],shape);programs)
    positions(ps)=isnothing(ps) ? nothing : sites(ps,shape[2])
    function pack(q)
        witness=isnothing(q.witness) ? nothing : map(positions,q.witness)
        (;command=q.command,delta=q.delta,teachers=q.teachers,witness,
          forward=positions(q.forward),direct=positions(q.direct))
    end
    (;id=item["id"],lesson=item["lesson"],status=String(result.status),
      questions=pack.(result.questions))
end

function run(source,out)
    ispath(out) && error("Refuse to overwrite predictions")
    programs=Dict{Int,F.Normalizer}()
    open(out,"w") do stream
        for line in eachline(source)
            println(stream,JSON.json(solve(JSON.parse(line),programs)))
        end
    end
    println(length(programs)," carriers")
end
end
if abspath(PROGRAM_FILE)==@__FILE__
    ReversalTrial.run(ARGS...)
end
