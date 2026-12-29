"""Submit only the unresolved questions reinstated by verified failures."""
module RegionFeedback
include("v22_context_regions.jl")
const X=ContextRegions
const C=X.C
const G=X.G
const T=X.T
const N=X.N

function commands(table)
    unique=NamedTuple[]
    for r in table["proposals"]
        r["kind"]=="neighbor" || continue
        push!(unique,(;command=Tuple(Int.(r["command"])),options=[r]))
    end
    for r in table["disputed"]
        push!(unique,(;command=Tuple(Int.(r["command"])),options=r["options"]))
    end
    [(;q.command,options=[(;id=r["program"],origin=Tuple(Int.(table["commands"][only(r["witness"])])))
        for r in q.options]) for q in unique]
end

function discover(train,request)
    Set(keys(train))==Set(["catalog","panel"]) && Set(keys(request))==Set(["frame","following","before","after"]) ||
        error("Unexpected answer")
    catalog,panel=train["catalog"],train["panel"]
    scope=T.semantic_hash(request["frame"])
    scope==catalog["before"] && request["frame"]==panel["frame"] || error("Changed predecessor")
    questions=commands(catalog)
    open=Set(q.command for q in questions)
    admissions=NamedTuple[]
    bank=Dict{String,NamedTuple}()
    for a in C.B.observations(panel)
        a.command in open || continue
        a.before==scope && a.boundary==:continuous || error("Changed experiment")
        C.A.replay(a)
        endpoint=C.ordered(a.endpoint)
        windows=C.ordered.(a.windows)
        id=T.semantic_hash((scope,endpoint,windows))
        bank[id]=(;id,endpoint,windows)
        push!(admissions,(;scope,a.command,a.event,answer=id))
    end
    proof=G.repair_region(scope,questions,admissions)
    ids=sort!(unique(String[r.answer for r in proof.claims]))
    current=[bank[id] for id in ids]
    before=T.matrix_frame(request["frame"])
    after=T.matrix_frame(request["following"])
    a=X.Edit[Tuple(Int.(t)) for t in request["before"]]
    b=X.Edit[Tuple(Int.(t)) for t in request["after"]]
    advanced=[X.transport(before,after,a,b,r) for r in current]
    removed=sort!(unique(String[e for r in proof.claims for p in r.proofs for e in p.events]))
    challenges=NamedTuple[]
    for e in removed
        test=G.repair_region(scope,questions,admissions;retired=[e])
        push!(challenges,(;event=e,retained=[c.id for c in test.claims]))
    end
    (;admissions,proof,current,advanced,challenges)
end

function run(input,target,output)
    !ispath(output) || error("Duplicate policy")
    training=T.content_hash_file(input)
    application=T.content_hash_file(target)
    backend=N.contract()
    result=N.with_backend(backend) do
        discover(T.parse_json(read(input,String)),T.parse_json(read(target,String)))
    end
    T.content_hash_file(input)==training && T.content_hash_file(target)==application || error("Changed source")
    T.atomic_json(output,(;training,application,backend,result...))
end

if abspath(PROGRAM_FILE)==@__FILE__
    if ARGS==["--stream"]
        for line in eachline(stdin)
            files=T.parse_json(line)
            length(files)==3 && all(p->p isa String,files) || error("Unexpected request")
            run(files...)
            println("ISSUED ",T.content_hash_file(last(files)))
            flush(stdout)
        end
    else
        run(ARGS...)
    end
end
end
