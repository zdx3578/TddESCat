module FiniteLineage
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory
const scope=T.PORTFOLIO_SCOPE

function packet(row)
    command=Tuple(row["command"])
    command isa NTuple{3,Int} || error("bad command")
    counts=Dict{NTuple{3,Int},Int}()
    for line in row["rows"]
        length(line)==4 && all(v->v isa Int,line) || error("bad occurrence")
        a,b,c,n=line
        all(i->0<=i<16,(a,b,c)) && n>0 && !haskey(counts,(a,b,c)) || error("ambiguous counts")
        counts[a,b,c]=n
    end
    (;before=row["before"],event=row["event"],at=row["at"],decision=row["decision"],command,counts)
end

function append_observation!(k,r)
    # At no time does the synthesizer see the critic, port names, reader,
    # expected definitions, later outcomes or destruction cases.
    item=(;r.before,r.event,r.at,rows=T.portfolio_examples(r.counts))
    release=T.register_output_construction!(k,T.portfolio_interface(),scope,[item])
    release.status in (:complete,:partial,:reused) || error("incomplete release")
    release
end

# Only the region on which the forecasts agree is sent to this reader.
# Unknown rows remain outside the paid count even on the swapped check.
function consume!(k,r,proof,reader)
    selected=filter(pair->first(pair)[1]==first(pair)[2],r.counts)
    request=(;reader,selected=[3],arguments=(;r.decision))
    batch=T.apply_finite_counts!(k,proof.definition,scope,r.at,r.before,r.command,[request],selected;reads=[r.event])
    isempty(batch.uses) && return (;batch.status,value=nothing,receipt=nothing)
    use=only(batch.uses)
    use.status==:read || return use
    # The consumer formats the verified projection after payment.
    (;use.status,use.receipt,value=(;agreed=sum(values(selected)),missed=only(use.value.counts),
        unknown=use.value.missing))
end

function swapped(p,counts)
    swap=zeros(Int,3)
    for ((a,b,c),n) in counts
        answer=T.execute_finite(p.program,[b,a,c])
        if isnothing(answer)
            swap[3]+=n
        else
            swap[1]+=answer[1]*n
            swap[2]+=answer[2]*n
        end
    end
    swap
end

function cut(bank,proof,r,paid,role,test,removed)
    k=deepcopy(bank)
    deps=k.dependencies
    cap=k.constructions.capabilities[proof.definition]
    T.invalidate_dependents!(deps,removed)
    lost=sort!([deps.owners[id].origin.shape for id in cap.dependencies if id in deps.invalid])
    live=isempty(lost)
    # The immutable declaration has no empirical premise of its own.
    # Losing jurisdiction revokes the release and every paid use of it.
    cap.article.id ∉ deps.invalid && cap.article.body.definition==T.response_digest(cap.program) ||
        error("the pure declaration changed")
    for id in (paid.receipt.id,cap.support)
        (id in deps.invalid)!=live || error("incomplete revocation at $role, $test, $id, $lost")
    end
    probe=consume!(k,r,proof,"rebind")
    if live
        probe.status==:read && probe.value==paid.value && probe.receipt.id!=paid.receipt.id ||
            error("independent alternative failed")
        now=T.portfolio_proof(k,r.at)
        now.definition==proof.definition && now.support==proof.support || error("substituted surviving proof")
        sources=now.sources
        alternatives=now.alternatives
    else
        probe.status==:withdrawn && isnothing(probe.receipt) && isnothing(probe.value) ||
            error("read after withdrawal")
        sources=String[]
        alternatives=Int[]
    end
    (;shape=role,test,removed=sort!(unique(removed)),live,sources,alternatives,lost)
end

function challenge(bank,proof,rows,slot,paid)
    r=rows[slot]
    cases=NamedTuple[]
    cap=bank.constructions.capabilities[proof.definition]
    for id in cap.dependencies
        entry=bank.dependencies.owners[id].origin
        ends=[e==r.before ? b : e for (b,e) in entry.proof_paths]
        r.before ∉ ends && r.event ∉ ends || error("removed the client")
        push!(cases,cut(bank,proof,r,paid,entry.shape,"one",ends[1:1]))
        push!(cases,cut(bank,proof,r,paid,entry.shape,"all",ends))
    end
    # Withdrawing the new client's own evidence must only invalidate the
    # client's use. Nothing in this occurrence was available to the teacher.
    orphan=deepcopy(bank)
    T.invalidate_dependents!(orphan.dependencies,[r.event])
    current_withdrawn=paid.receipt.id in orphan.dependencies.invalid &&
        T.live_finite(orphan,proof.definition,scope,r.at)==:live &&
        consume!(orphan,r,proof,"rebind").status==:withdrawn
    empty=T.OnlineKnowledge()
    isempty(empty.constructions.capabilities) || error("reused a populated bank")
    for j in 1:slot-1
        append_observation!(empty,rows[j])
    end
    rebuilt=T.portfolio_proof(empty,r.at)
    same=consume!(empty,r,rebuilt,"restored")
    restored=proof==rebuilt && same.status==:read && same.value==paid.value
    detached=paid.receipt.id in orphan.dependencies.invalid &&
        !haskey(empty.constructions.capability_uses,paid.receipt.id) && same.receipt.id!=paid.receipt.id
    restored && detached && current_withdrawn || error("invalidated call was revived or lost")
    (;r.at,cases,restored,detached,current_withdrawn)
end

function run(directory)
    request=T.parse_json(read(joinpath(directory,"inputs.json"),String))
    binding=request["binding"]
    request["schema"]===1 && binding["inputs"]==T.program_digest(request["rows"]) ||
        error("unbound inputs")
    rows=packet.(request["rows"])
    all(diff(getproperty.(rows,:at)) .> 0) && allunique(getproperty.(rows,:event)) ||
        error("unordered observations")
    target=request["target"]
    isnothing(target) || target in eachindex(rows) || error("wrong target")
    k=T.OnlineKnowledge()
    results=NamedTuple[]
    trial=nothing
    for (i,r) in pairs(rows)
        proof=T.portfolio_proof(k,r.at)
        report=nothing
        if !isnothing(proof.definition)
            paid=consume!(k,r,proof,"agreement")
            paid.status==:read || error("unpaid reader")
            n=length(k.constructions.capability_uses)
            consume!(k,r,proof,"agreement")==paid && n==length(k.constructions.capability_uses) ||
                error("duplicate payment")
            report=(;paid.value...,swap=swapped(proof,r.counts))
            i==target && (trial=challenge(k,proof,rows,i,paid))
        end
        release=append_observation!(k,r)
        after=T.portfolio_proof(k,r.at+1)
        push!(results,(;r.at,before=T.program_digest(proof),after=T.program_digest(after),
            release.definition,release=String(release.status),paid=report))
    end
    path=joinpath(directory,"native.json")
    ispath(path) && error("output exists")
    open(path,"w") do io
        T.JSON.json(io,(;binding,results,challenge=trial))
    end
    println(path," steps=",length(rows)," cases=",isnothing(trial) ? 0 : length(trial.cases))
    flush(stdout)
end

if abspath(PROGRAM_FILE)==@__FILE__
    N.with_backend(N.contract()) do
        foreach(run,ARGS)
    end
end
end
