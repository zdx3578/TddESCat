# Same two roots, grammar, checker and held-out task. The control receives
# no plan, body, authority, previous trial or answer from an adopted parent.
using Test,TddESCat
const T=TddESCat

function unassisted_trials(parent,inputs)
    T.response_digest(parent.body)==parent.definition && parent.body.solver==:original ||
        error("Expected the original producer")
    trials=NamedTuple[]
    for t in inputs
        # reader_atoms has already established the first private witness
        # and that all rows agree. Choose the first two raw occurrences,
        # as in repetition_trials, and vary just the reader.
        length(t.rows)>=2 && !isempty(first(t.rows)) && allequal(t.rows) ||
            error("Not a repeated row")
        T.reader_observations!(trials,t,firstindex(t.rows))
    end
    return trials
end

function fit_fold(parent,inputs,transport)
    trials=parent.body.solver==:original ? unassisted_trials(parent,inputs) : T.reader_trials(parent,inputs)
    result=transport ? T.derive_reader(parent,trials) : (;program=T.synthesize_reader(parent,trials))
    T.checked_reader(result.program,parent)
    return (;trials,result...)
end

function paired_fit(materials,groups,invalid,blocked,parent,transport)
    inputs=T.reader_inputs(materials,groups,invalid,blocked,2)
    length(inputs)==2 || error("Missing independent inputs")
    proposal=fit_fold(parent,inputs,transport)
    return (;roots=[(;t.target,t.proof) for t in inputs],proposal...)
end

function parent_study(chain,raw)
    transactions=chain["receipts"]
    groups=Dict{String,String}(chain["groups"])
    records=chain["records"]
    load(ref)=records[ref]
    tx=only(t for t in transactions if any(r->get(r,"kind",nothing)=="reader",t["results"]))
    test=only(t for t in transactions if any(r->get(r,"kind",nothing)=="reader_adoption",t["results"]))
    r=load(tx["ref"])
    heldout=load(test["ref"])
    @test r["source_sequence"]<tx["event"]["sequence"]<heldout["source_sequence"]<test["event"]["sequence"]
    ledger=Dict{String,String}(tx["before"])
    invalid=Set{String}(tx["invalid"])
    live=T.active_lineage(load,ledger,groups,invalid,r["game"])
    @test !isempty(live.claims) && T.same_lineage(r["discovery"]["generator"],live)
    removed=T.active_lineage(load,ledger,groups,union(invalid,[first(live.claims)]),r["game"])
    @test removed==T.original_lineage()
    materials=T.revision_materials((),r["interventions"])
    fit(p,transport=true)=paired_fit(materials,groups,invalid,live.groups,p,transport)
    base=fit(removed.generator)
    learned=fit(live.generator)
    restored=fit(removed.generator)
    @test base==restored
    paid=r["discovery"]["reader_revision"]
    for (candidate,p) in ((learned,live.generator),(base,removed.generator))
        @test candidate.program==T.synthesize_reader(p,candidate.trials)
    end
    @test base.derivation.inversions==1 && learned.derivation.inversions==0
    @test base.derivation.work>learned.derivation.work==0
    for k in keys(learned)
        k==:derivation && !haskey(paid,"derivation") && continue
        @test T.response_digest(learned[k])==T.response_digest(paid[string(k)])
    end
    @test base.roots==learned.roots && base.trials==learned.trials
    @test base.program.definition!=learned.program.definition
    @test Base.structdiff(base.program.body,(parent="",))==Base.structdiff(learned.program.body,(parent="",))
    for root in base.roots
        @test isdisjoint(root.target.groups,live.groups)
    end
    roots=T.reader_inputs(materials,groups,invalid,live.groups,2)
    old=T.repetition_trials([(;t.target.id,t.rows,reader=T.cover_reader()) for t in roots])
    @test old.trials==filter(t->t.reader.kind==:all,base.trials)
    for (candidate,p) in ((learned,live.generator),(base,removed.generator))
        @test fit(p,false)==Base.structdiff(candidate,(derivation=nothing,))
    end
    times=NamedTuple[]
    direct=NamedTuple[]
    # Four arms, each at every position once in four rounds.
    for round in 1:20
        for transport in (mod(round-1,4)<2 ? (false,true) : (true,false))
            for enabled in (isodd(round) ? (false,true) : (true,false))
                parent=enabled ? live.generator : removed.generator
                cost=@timed fit(parent,transport)
                expected=enabled ? learned : base
                @test cost.value==(transport ? expected : Base.structdiff(expected,(derivation=nothing,)))
                push!(transport ? times : direct,(;round,enabled,elapsed_ns=T.compression_ns(cost),allocated=cost.bytes))
            end
        end
    end
    claim=T.parse_json(tx["after"]["reader/"*paid["id"]])
    h=only(T.reader_inputs(T.revision_materials((),heldout["interventions"]),groups,
        Set{String}(test["invalid"]),claim["groups"],1))
    independent=heldout["discovery"]["reader_revision"]
    @test h.target.id==independent["target"]["id"] && h.proof==independent["proof"]
    function evaluate(t)
        arms=[T.reader_arm(t,p) for p in (nothing,base.program,learned.program,nothing)]
        @test all(a->a.answers==first(arms).answers,arms)
        @test getproperty.(arms,:supplied)==[length(t.rows),1,1,length(t.rows)]
        return (;t.target,t.proof,arms)
    end
    validation=evaluate(h)
    @test T.response_digest(validation.arms[1].answers)==T.response_digest(independent["arms"][1]["answers"])
    adoption=T.parse_json(test["after"]["fold/"*paid["id"]])
    after=NamedTuple[]
    for item in raw
        delivery=get(get(item,"check",Dict()),"receipt_guard",nothing)
        isnothing(delivery) && continue
        e=item["event"]
        @test e["sequence"]>adoption["sequence"] && delivery["reader"]==learned.program.definition
        m=only(s["material"] for s in item["check"]["discovery_sources"] if s["definition"]==delivery["target"])
        inputs=T.reader_inputs([m],groups,Set{String}(chain["ingestion"][e["event_id"]]["invalid"]),
            adoption["groups"],1)
        push!(after,(;event=e["event_id"],sequence=e["sequence"],evaluate(only(inputs))...))
    end
    @test !isempty(after)
    return (;source=tx["ref"],check=test["ref"],removed=first(live.claims),base,learned,restored,
        times,direct,validation,after)
end

@testset "撤掉第一代后，同根同语法独立拟合并核对所有实用问题" begin
    length(ARGS)==2 && !ispath(ARGS[2]) || error("Expected verified input folder and new output")
    study=parent_study(T.read_json(joinpath(ARGS[1],"chain.json")),T.read_json(joinpath(ARGS[1],"raw.json")))
    T.atomic_json(ARGS[2],study)
end
