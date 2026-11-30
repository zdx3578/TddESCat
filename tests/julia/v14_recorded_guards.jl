# Recompute competing conditions on endpoint pixel changes in actual receipts.
using TddESCat
const TC = TddESCat

function check_guards(public)
    source = TC.read_json(joinpath(public,"arc-source.json"))
    source["environment"] == "official_offline_http" || error("Expected an original official run")
    entries = TC.recover_run(TC.RunStore(public);read_only=true)
    checked = scoped = 0
    for action in unique(e.observation.action for e in entries)
        action["id"] == 0 && continue
        rows = [(id=b.event["event_id"],before=last(a.observation.frames),after=last(b.observation.frames),
                 previous=a.observation.action["id"]) for (a,b) in zip(entries,Iterators.drop(entries,1))
                if b.observation.action==action && a.observation.levels_completed==b.observation.levels_completed &&
                   size(last(a.observation.frames))==size(last(b.observation.frames))]
        length(rows) >= 3 || continue
        ids = [r.id for r in rows]
        pool = TC.RecentAction.(sort!(unique(r.previous for r in rows)))
        all_masks = unique(Tuple(r.before[cell] != r.after[cell] for r in rows) for cell in eachindex(first(rows).before))
        for mask in all_masks
            good,bad = findall(identity,collect(mask)),findall(!,collect(mask))
            isempty(good) || isempty(bad) || begin
                observed = (p,i) -> TC.evaluate_predicate(p,rows[i].before,nothing,(0,0),[rows[i].previous])
                result = TC.search_guards(ids,good,bad,pool,observed)
                @assert result.complete
                pending = nothing
                bounded = result
                for _ in 1:result.visited+1
                    bounded = TC.search_guards(ids,good,bad,pool,observed;max_work=1,frontier=pending)
                    bounded.complete && break
                    pending = TC.unpack_cognition(TC.parse_json(TC.JSON.json(TC.pack_cognition(bounded.frontier))))
                end
                @assert bounded.complete && bounded.local_support == result.local_support && bounded.support == result.support
                @assert TC.predicate_key.(bounded.atoms) == TC.predicate_key.(result.atoms)
                if result.feasible
                    all_sources = Set{String}()
                    for terms in TC.guard_alternatives(result.atoms)
                        expected = Set(ids[i] for i in good if all(p -> observed(p,i)==TC.proven,terms))
                        @assert !isempty(expected) && Set(TC.guard_witnesses(result,terms)) == expected
                        union!(all_sources, expected)
                        @assert all(i -> any(p -> observed(p,i)==TC.disproven, terms), bad)
                    end
                    @assert Set(TC.guard_support_reads(result)) == all_sources
                    @assert TC.guard_branch_reads(bounded) == TC.guard_branch_reads(result)
                    scoped += !isempty(result.local_support)
                end
                checked += 1
            end
        end
    end
    return (;game=source["game_id"],events=length(entries),checked,scoped)
end

isempty(ARGS) && error("Expected real public receipt directories")
for path in ARGS
    println(check_guards(path))
end
