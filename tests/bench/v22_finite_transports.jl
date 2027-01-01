module FiniteTrial
using TddESCat
import JSON
const F=TddESCat.FiniteTransports
function support(row,shape)
    h,w=shape
    issorted(row) && all(n->n isa Integer && !(n isa Bool) && 1<=n<=h*w,row) ||
        error("Bad support")
    F.Point[(rem(n-1,w),div(n-1,w)) for n in row]
end
sites(ps,width)=sort!([y*width+x+1 for (x,y) in ps])

function solve(item,programs)
    shape=Tuple(Int.(item["shape"]))
    cmd=Tuple(Int.(item["command"]))
    b=Int(item["mark"])
    rows=F.Trial[F.Trial(String(r["event"]),cmd,shape,b,support(r["before"],shape),
                         support(r["after"],shape)) for r in item["rows"]]
    f=F.fit(rows)
    path=F.cycle(f,cmd,b,last(rows).target;programs)
    signatures=[(c.axis,c.size,c.step,c.first,c.last) for c in f.carriers]
    decisions=[sites(ps,shape[2]) for ps in path.steps]
    (;id=item["id"],lesson=item["lesson"],status=String(f.status),plain=f.plain,
      carriers=signatures,latest=F.displacement(last(rows)),cycle=String(path.status),steps=decisions)
end

function run(source,out)
    ispath(out) && error("Refuse to overwrite decisions")
    programs=Dict{Int,F.Normalizer}()
    open(out,"w") do stream
        for line in eachline(source)
            println(stream,JSON.json(solve(JSON.parse(line),programs)))
        end
    end
    for m in sort!(collect(keys(programs)))
        p=programs[m]
        println(JSON.json((;size=m,programs=p.programs,attempted=p.attempted)))
    end
end
end
if abspath(PROGRAM_FILE)==@__FILE__
    FiniteTrial.run(ARGS...)
end
