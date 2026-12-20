# The task extractor supplies public occurrences, never selected rows.
# Only these training cohorts are visible to the revision functions.
using TddESCat
const T=TddESCat

function induce(sources)
    roots=[(;id=s["id"],reader=T.cover_reader(Symbol(s["kind"])),
        rows=[Int[r...] for r in s["rows"]]) for s in sources]
    trials=T.deletion_trials(roots)
    trials.status==:observed || error("Unfinished reader induction")
    direct=T.deletion_definition(filter(r->r.reader.kind==:all,trials.trials))
    changed=T.revise_deletion_method(trials.trials)
    direct.status==changed.status==:generated && changed.initial.status==:missing_reader ||
        error("No independently demonstrated reader conflict")
    return (;trials,direct,changed)
end

function test_reader(method,target,reader)
    rule=T.emit_deletion_rule(method,reader)
    isnothing(rule) && return (;reader,status=:unavailable)
    rows=[Int[row...] for row in target["rows"]]
    cut=T.apply_deletion_rule(rule,rows)
    events=String[target["events"]...]
    answer=if reader==T.cover_reader()
        T.checked_cover_solve!(T.CoverSolves(),rows,events,:learned,rule)
    end
    return (;reader,status=:generated,rule,cut,kept_events=events[cut.kept],answer)
end

function transfer(data)
    readers=(T.cover_reader(),T.cover_reader(:any),T.cover_reader(:all;threshold=2),
        T.cover_reader(:count),T.cover_reader(:weighted))
    function results(m)
        [(;id=t["id"],calls=[test_reader(m,t,r) for r in readers]) for t in data["targets"]]
    end
    model=induce(data["sources"])
    base=results(model.direct)
    updated=results(model.changed)
    # Delete the reader-dependent program, and reconstruct its descendants
    # starting at the original one-reader induction. No target is an input.
    prior=T.parse_json(T.JSON.json(filter(r->r["kind"]=="all",data["sources"])))
    roots=[(;id=s["id"],reader=T.cover_reader(),rows=[Int[r...] for r in s["rows"]]) for s in prior]
    removed=results(T.deletion_definition(T.deletion_trials(roots).trials))
    regenerated=induce(T.parse_json(T.JSON.json(data["sources"])))
    after=results(regenerated.changed)
    return (;model,base,updated,removed,regenerated,after)
end

if abspath(PROGRAM_FILE)==abspath(@__FILE__)
    println(T.JSON.json(transfer(T.parse_json(read(stdin,String)))))
end
