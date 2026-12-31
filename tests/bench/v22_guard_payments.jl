# Diagnostic replay with event labels in place of confirmation groups.
# A physical arm supplies the primary command. No ballot gets control
# credit and no new event is assigned an independent confirmation root.
include("v22_guard_choices.jl")
const R=T.RevisionTrials

function settle(d,groups,preview,selected,dir,arm)
    before=d.before
    plan=(;before,revision_preview=preview)
    ballot=R.ballot(before,preview.trial)
    service=T.ServiceRound()
    push!(service.remaining,T.service_question_key(:base,("coverage",selected)))
    service.number=2
    ar=T.task_arbitration((;action=G.action(selected),reason="coverage"),nothing,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false,
        generated_offers=(),open_questions=(ballot,),compatible_service_votes=true,source_routes=true,service)
    @assert ar.choice.action==G.action(selected)
    contracts=T.freeze_question_contracts(ar,(;action=ar.choice.action),before,(),nothing)
    revision=R.freeze(plan,ar,contracts)
    @assert revision.admission.served==(preview.trial.command==selected)
    @assert !revision.admission.changed && !revision.admission.ranked
    order=(;before,selected,reads=D.source_ids(d),authority=false,
        protection=(;image=G.route_image((;frames=[d.frame]))),revision)
    R.authorize(plan,order,(;ar.ranking_ready,ar.served,contracts))

    # Access the reply only after authorization and freezing.
    path=joinpath(dir,"arms","$arm.jsonl.gz")
    io=T.CodecZlib.GzipDecompressorStream(open(path))
    lastline=""
    try
        for line in eachline(io)
            lastline=line
        end
    finally
        close(io)
    end
    receipt=T.parse_json(lastline)["response"]
    echo=receipt["action_input"]
    @assert echo["id"]==first(selected) && echo["data"]==filter(x->first(x)!="id",G.action(selected))
    info=T.parse_json(read(joinpath(dir,"results.json"),String))["proofs"][string(arm)]
    @assert info["status"]=="aligned" && T.semantic_hash(receipt)==info["receipt"]
    frames=Matrix{UInt8}[permutedims(reduce(hcat,UInt8.(r) for r in f)) for f in receipt["frame"]]
    payment=R.payment(order,"fork/$arm",d.frame,(;frames,),groups,"continuous")
    @assert !payment.authority && payment.trial.status==(revision.admission.served ? "unknown" : "not_issued")
    (;arm,order,payment)
end

function use_menu(d,request,prior)
    commands=sort!(unique([s.command for s in d.samples if first(s.command) in prior["available_actions"]]))
    groups=Dict(s.event=>s.event for s in d.samples)
    book=G.Memory()
    G.align!(book,d.anchor)
    book.last=d.before
    remaining=request["horizon"]-request["number"]+1
    function propose(;available=remaining,origins=groups,invalid=Set{String}(),offer=nothing)
        snap=(;permissions=(;mode="full"),protection=(;remaining=available,))
        R.proposal(book,d,commands,(;offer,),origins,snap,invalid)
    end
    preview=propose()
    @assert isnothing(propose(available=1)) && isnothing(propose(offer=(;kind="continue")))
    missing=propose(origins=Dict{String,String}())
    @assert isnothing(missing) || isnothing(missing.trial)
    payments=NamedTuple[]
    if !isnothing(preview) && !isnothing(preview.trial)
        trial=preview.trial
        for ref in (trial.id,trial.binding,trial.problem,first(trial.sources))
            other=propose(invalid=Set([ref]))
            @assert isnothing(other) || isnothing(other.trial) ||
                (other.trial.binding!=trial.binding && ref ∉ other.trial.sources)
        end
        for test in request["arms"]
            command=Tuple(Int.(test["command"]))
            @assert command in commands
            push!(payments,settle(d,groups,preview,command,request["dir"],test["id"]))
        end
    end
    (;game=request["game"],index=request["index"],number=request["number"],commands,preview,payments)
end

function review(long,short,dir,output)
    value=T.parse_json(read(joinpath(dir,"discovery.json"),String))
    bygame=Dict{Tuple{Int,String},Dict{Int,Vector{Any}}}()
    for arm in value["tests"]
        e=value["entries"][arm["index"]+1]
        key=(e["horizon"],e["game"])
        index=get!(bygame,key,Dict{Int,Vector{Any}}())
        rows=get!(index,e["index"],Any[merge(e,Dict("arms"=>Any[],"dir"=>dir))])
        push!(only(rows)["arms"],arm)
    end
    !ispath(output) || error("Output already present")
    open(output,"w") do sink
        for ((horizon,game),queries) in bygame
            check_prefixes(joinpath(horizon==50 ? short : long,game*".jsonl.gz"),queries,sink;visit=use_menu)
            println(game," ",length(queries))
        end
    end
end
if abspath(PROGRAM_FILE)==@__FILE__
    N.with_backend(N.contract()) do
        review(ARGS...)
    end
end
