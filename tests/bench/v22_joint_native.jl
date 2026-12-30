# Replay only checked teacher terms. A new problem is a previous
# contradiction, with no selected port or future label on the wire.
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory

function failure(q)
    isnothing(q) && return nothing
    ports=Int.(q["ports"])
    program=T.term_shape(T.revision_term(T.Slot(0),ports))
    T.response_digest(program)==T.response_digest(q["program"]) || error("Changed predecessor")
    (;parent=q["parent"],issued=q["issued"],settled=q["settled"],row=q["row"],
      event=q["event"],expected=q["expected"],ports,program)
end

function witness(q)
    old=T.Slot(0)
    ports=Int.(q["ports"])
    trial=(;at=q["at"],scope=q["scope"],events=String.(q["events"]),test=q["test"],
        issued=2*q["verified"],settled=2*q["verified"]+1,old,new=T.revision_term(old,ports),
        rows=[Int.(r) for r in q["rows"]],target=Int.(q["target"]),query=Int.(q["query"]),
        actual=q["actual"],ports,phase=:before,effect=:pure,dependencies=String.(q["support"]),
        purpose=Symbol(q["purpose"]),failure=failure(q["failure"]),learn_bindings=true)
    T.revision_verdict(trial)===:observed && T.revision_roots_for(trial)==trial.dependencies ||
        error("Invalid or augmented teaching material")
    trial
end

function request(q)
    Set(keys(q))==Set(("at","events","groups","dependencies","members","rows","target","purpose",
                       "binding","sensors","ports","parent","failure")) || error("Unexpected target input")
    old=failure(q["failure"])
    ports=Int.(q["ports"])
    ports==old.ports || error("Given a solution to the new problem")
    r=(;events=String.(q["events"]),groups=String.(q["groups"]),dependencies=String.(q["dependencies"]),
        at=q["at"],rows=[Int.(row) for row in q["rows"]],target=Int.(q["target"]),members=Int.(q["members"]),
        purpose=Symbol(q["purpose"]),ports,parent=q["parent"],failure=old)
    r.purpose===:aggregate && (r=merge(r,(;binding=Tuple(q["binding"]))))
    !isempty(q["sensors"]) && (r=merge(r,(;sensors=Int.(q["sensors"]))))
    T.valid_repair(r) || error("Invalid original contradiction")
    r
end

function screen(raw)
    length(raw)==64 && all(r->length(r)==64 && all(c->c isa Int && 0<=c<=255,r),raw) ||
        error("Foreign screen")
    UInt8[raw[y][x] for y in 1:64,x in 1:64]
end

function publish(q)
    trial=T.OnlineKnowledge()
    pair=T.publish_revision!(trial,map(witness,q["teachers"])...)
    pair.status===:published || error("Unverified ancestor")
    prior=deepcopy(trial)
    for old in q["existing"]
        p=T.publish_revision!(prior,map(witness,old["examples"])...;parent=pair.id)
        p.id==old["id"] && p.status===:published || error("Different previous publication")
    end
    a,b=map(witness,q["proof"])
    issued=T.publish_revision!(trial,a,b;parent=pair.id)
    stored=T.publish_revision!(prior,a,b;parent=pair.id)
    issued.status===:published && issued.generation==2 &&
        stored.status===(isempty(q["existing"]) ? :published : :reproved) &&
        stored.definition==issued.definition && stored.claim==issued.claim ||
        error("Changed program or false novelty")
    T.verify_revision_tasks(trial) && T.verify_revision_tasks(prior) || error("Broken proof")
    removals=NamedTuple[]
    for test in (a.test,b.test)
        erased=deepcopy(trial)
        T.invalidate_dependents!(erased.dependencies,[test])
        pair.id in T.revision_publications(erased) && issued.id in erased.dependencies.invalid ||
            error("Teacher deletion ineffective")
        compared=deepcopy(prior)
        T.invalidate_dependents!(compared.dependencies,[test])
        retained=stored.id in T.revision_publications(compared)
        known=prior.constructions.method_tasks[stored.id]
        retained==any(p->test ∉ p.support,known.proofs) || error("Dropped independent alternative")
        push!(removals,(;test,retained))
    end
    (;trial,pair,issued,stored,removals,after=max(a.settled,b.settled))
end

function solve()
    state=ledger=proposal=nothing
    previous=0
    for raw in eachline(stdin)
        q=T.parse_json(raw)
        kind=q["op"]
        exact(names...)=Set(keys(q))==Set(("op",names...))
        if kind=="open"
            isnothing(state) && exact("teachers","existing","proof") || error("Duplicate opening")
            state=publish(q)
            (;pair,issued,stored,removals)=state
            ledger=T.revision_history(state.trial,7)
            state.trial.constructions.method_tasks[T.REVISION_HISTORY]=ledger
            previous=state.after÷2
            answer=(;pair,issued,stored,removals)
        elseif kind=="issue"
            !isnothing(state) && isnothing(proposal) && q["sequence"]==previous+1 &&
                exact("sequence","before","available","frame","command","earlier","requests","profile") ||
                error("Unissued or labelled inquiry")
            cmd=Tuple(q["command"])
            first(cmd) in q["available"] || error("Unknown action")
            screen_now=screen(q["frame"])
            wants=Dict((Symbol(x[1]),x[2])=>Int.(x[3]) for x in q["requests"])
            profile=q["profile"]
            if !isnothing(profile)
                profile=(;binding=Tuple(profile["binding"]),requested=Int.(profile["requested"]))
            end
            step=(;event=q["before"],command=Tuple(q["earlier"]),size=size(screen_now))
            ledger=merge(ledger,(;sequence=previous,previous=step))
            k=state.trial
            k.constructions.method_tasks[T.REVISION_HISTORY]=ledger
            ready=T.revision_calls(ledger,screen_now,cmd,k.dependencies.invalid,wants,profile)
            calls=NamedTuple[]
            for c in ready.calls
                item=ledger.active[c.id]
                owner=k.dependencies.owners[c.id]
                c.method==state.issued.id && owner.origin.method==c.method && item.invocation in owner.reads &&
                    c.id ∉ k.dependencies.invalid || error("Foreign or invalid caller")
                for member in c.members
                    row=T.revision_inputs(screen_now,member,cmd,step.command,item,profile)
                    T.revision_prediction(item.new,item.rows,item.target,row)==c.expected ||
                        error("Wrong executable result")
                    push!(calls,(;id=c.id,member,c.expected,row))
                end
            end
            proposal=(;calls,screen_now)
            answer=(;calls)
        elseif kind=="pay"
            !isnothing(proposal) && exact("sequence","event","group","frame","totals","requests","views") &&
                q["sequence"]==previous+1 || error("Wrong payment")
            previous+=1
            frame=screen(q["frame"])
            group=q["group"]
            k=state.trial
            verdicts=NamedTuple[]
            for c in proposal.calls
                t=ledger.active[c.id]
                valid=!isnothing(group) && group==q["event"] && group ∉ t.groups && group ∉ t.teaching
                actual=nothing
                status=:unknown
                if valid
                    n=c.member
                    if t.purpose===:aggregate
                        actual=q["totals"][n]
                    else
                        value=T.revision_at(frame,n)
                        actual=t.purpose===:terminal ? value : Int(t.rows[1][1]==value)
                    end
                    status=c.expected==actual ? :supported : :refuted
                    if status===:refuted
                        members=setdiff(t.members,[n])
                        if isempty(members)
                            delete!(ledger.active,c.id)
                            T.invalidate_dependents!(k.dependencies,[c.id])
                        else
                            ledger.active[c.id]=merge(t,(;members))
                        end
                    end
                end
                push!(verdicts,(;c.id,c.member,actual,status))
            end
            extra=(;version=7,repairs=NamedTuple[])
            used=Set{String}()
            for input in q["requests"]
                r=request(input)
                r.at==2previous+1 && r.at>state.after && last(r.events)==q["event"] &&
                    group==last(r.groups) && r.parent==state.pair.id || error("Changed source time")
                for e in r.events
                    stamp=screen(q["views"][e])
                    e==q["event"] && stamp!=proposal.screen_now && error("Changed preimage")
                    ledger.snapshots[e]=(;frame=stamp,seal=T.content_hash(vec(stamp)))
                    push!(used,e)
                end
                id=T.revision_attempt!(k,ledger,extra,r,proposal.screen_now)
                !isnothing(id) && ledger.active[id].method==state.issued.id || error("Ad hoc substitute")
                for w in state.removals
                    erased=deepcopy(k.dependencies)
                    T.invalidate_dependents!(erased,[w.test])
                    id in erased.invalid && ledger.active[id].invocation in erased.invalid ||
                        error("Revoked child still eligible")
                end
            end
            used==Set(keys(q["views"])) || error("Extra unrequested observations")
            answer=(;verdicts,extra.repairs)
            proposal=nothing
        elseif kind=="close"
            !isnothing(state) && isnothing(proposal) && exact() || error("Incomplete history")
            answer=(;through=previous)
            state=ledger=nothing
        else
            error("Unknown phase")
        end
        println(stdout,T.JSON.json(answer))
        flush(stdout)
    end
    isnothing(state) || error("Incomplete review")
end

N.with_backend(N.contract()) do
    solve()
end
