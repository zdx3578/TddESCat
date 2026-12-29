# Excludes query checks. Compare full revision payloads over both frozen states.
# Arguments are a read-only capture directory, a new output directory, a game
# prefix and the first confirmed command number. Use the same script on both
# revisions. No query, HTTP request or action is issued.
using Profile, SHA
include(abspath("tests/bench/v21_program_rankings.jl"))
const N=T.NativeActionCategory
function snapshot(root,g,i)
    game=only(filter(d->startswith(d,g*"-"),readdir(root)))
    pub=joinpath(root,game,game,"public")
    journal=joinpath(pub,"learning","cognitive-journal")
    name=only(filter(d->endswith(d,"c"*lpad(i,9,"0")*"-settled.json"),readdir(journal)))
    digest=T.read_json(joinpath(journal,name))["manifest"]
    @show g i digest
    flush(stdout)
    frozen_offer(pub,digest)
end
function runpairs(pairs_to_check,event_id)
    syntax=T.RevisionSyntax()
    rows=T.mechanism_revisions!(syntax,pairs_to_check,(),event_id,false)
    (;rows,syntax)
end
function identify(result)
    # Compare the same ordered slots on either side of the v2 wire change.
    storage=isdefined(T,:revision_slot_table) ? T.revision_slot_table : T.pack_revision_terms
    check=storage(Dict{String,Any}("revisions"=>result.rows),result.syntax)
    rows=check["revisions"]
    out=String[]
    for row in rows
        push!(out,bytes2hex(sha256(T.JSON.json(row))))
    end
    push!(out,bytes2hex(sha256(T.JSON.json(get(check,"revision_terms",nothing)))))
    out
end
function assess(pairs_to_check,event_id,dest)
    trace=T.ExecutionTrace(T.RunStore(dest))
    m=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
        @timed runpairs(pairs_to_check,event_id)
    end
    @show trace.counters
    @show m.time m.bytes m.gctime m.compile_time length(m.value.rows) length(m.value.syntax.terms)
    flush(stdout)
    m.value
end
function replay(root,out,g,c)
    h=snapshot(root,g,c)
    old=h.state.knowledge
    next=snapshot(root,g,c+1)
    k=next.state.knowledge
    @assert next.entry.event["before_ref"]==h.entry.event["event_id"]
    event_id=next.entry.event["event_id"]
    before=Dict(m.rule.id=>m for m in old.active)
    pairs_to_check=collect(Iterators.flatten((((get(before,m.rule.id,nothing),m) for m in k.active),
        ((get(old.observed_conditions,r,nothing),m) for (r,m) in k.observed_conditions))))
    @show length(k.active) length(k.observed_conditions) length(pairs_to_check)
    @show sum(length(e.numeric.order) for (prior,m) in pairs_to_check for e in m.rule.effects if !isnothing(e.numeric);init=0)
    flush(stdout)
    T.with_session_learning(h.session,false) do
        ref=nothing
        for pass in 1:5
            GC.gc()
            if pass==2
                Profile.clear()
                @profile result=assess(pairs_to_check,event_id,out)
                for format in (:tree,:flat)
                    open(joinpath(out,string(format)*".txt"),"w") do io
                        Profile.print(IOContext(io,:displaysize=>(5000,255));format,maxdepth=80,mincount=4,recur=(format==:flat ? :off : :flat))
                    end
                end
            else
                result=assess(pairs_to_check,event_id,out)
            end
            current=identify(result)
            isnothing(ref) && (ref=current)
            @assert length(current)>1 && current==ref
        end
        write(joinpath(out,"proof.json"),T.JSON.json(ref))
        @show :verified length(ref)
    end
end
function main()
    root,out,g,i=ARGS
    isfile(joinpath(out,"proof.json")) && error("Existing comparison")
    mkpath(out)
    Profile.init(n=10^7,delay=0.002)
    replay(root,out,g,parse(Int,i))
end
N.with_backend(main,N.contract())
