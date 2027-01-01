# The only observations here precede the follow-up command. Regenerate
# the two old hypotheses, the conflict and every new forecast in Julia.
module ResponseTrial
import JSON, TddESCat
include("v22_inverse_reads.jl")
const R=TddESCat.MotionRevisions.MemberResponses
const I=InverseReads

function sample(item)
    command=item["command"]
    length(command)==3 && all(I.realint,command) || error("Invalid lesson command")
    R.Sample(String(item["event"]),Tuple(Int.(command)),I.snapshot(item["before"]).frame,
             I.snapshot(item["after"]).frame)
end

function solve(row)
    lessons=R.Sample[sample(o) for o in row["rows"]]
    a,b=row["prior"],row["target"]
    I.realint(a) && I.realint(b) || error("Invalid response role")
    m=R.revise(lessons,Int(a),Int(b))
    count=isempty(m.rules) ? nothing : R.minimum_classes(first(m.rules).classes)
    best=[x.delta for x in m.rules]
    result=R.composed(m,lessons,R.Sample[sample(o) for o in row["history"]])
    (;prior=m.prior,target=m.target,old=m.relative,surviving=m.surviving,mode=String(m.mode),
      admitted=m.admitted,classes=count,best,plan=result.plan,predictions=result.predictions)
end

function run(source,out)
    ispath(out) && error("Refuse to overwrite evidence")
    open(out,"w") do stream
        for line in eachline(source)
            item=JSON.parse(line)
            println(stream,JSON.json((;id=item["id"],lesson=item["lesson"],result=solve(item))))
        end
    end
end
end

if abspath(PROGRAM_FILE)==@__FILE__
    ResponseTrial.run(ARGS...)
end
