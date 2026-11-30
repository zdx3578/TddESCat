using TddESCat
const TC = TddESCat

# Use observed palette counts to check signed marginals and double-check the
# controller's exact probability and finite implication paths on the same data.
function check_factor(worker, public)
    source = TC.read_json(joinpath(public, "arc-source.json"))
    source["environment"] == "official_offline_http" || error("Expected a real official public session")
    events = TC.recover_run(TC.RunStore(public); read_only=true)
    checked = 0
    for (previous, current) in zip(events, Iterators.drop(events, 1))
        current.observation.game_id == source["game_id"] || error("Game identity mismatch")
        before, after = last(previous.observation.frames), last(current.observation.frames)
        size(before) == size(after) || continue
        ref = current.event["event_id"]
        colors = sort!(union(vec(before),vec(after)))
        length(colors) > 1 || continue
        counts = Dict(c => count(==(c),after) for c in colors)
        changes = Dict(c => counts[c] - count(==(c),before) for c in colors)
        nbits = ndigits(length(colors)-1; base=2)
        layout = (;order=collect(0:nbits-1),style="balanced")
        terms = map(enumerate(colors)) do (n, c)
            fraction = changes[c] // length(after)
            return (;literals=[(i,isodd((n-1)>>i)) for i in layout.order],
                weight=(string(numerator(fraction)),string(denominator(fraction))))
        end
        goal = Set(colors[2:2:end])
        signed = TC.rational_marginal!(worker, ref, layout, (;kind="terms",terms), [(0,true)])
        @assert TC.compute_has_value(signed.result) signed.result.detail
        @assert signed.value == sum(changes[c] for c in goal)//length(after)
        scope = TC.SuccessorScope(Set(colors),TC.proven,true,Set([ref]);weights=Dict(c=>n//length(after) for (c,n) in counts))
        @assert TC.transition_goal(scope,goal).mass == sum(counts[c] for c in goal)//length(after)
        encoding = TC.finite_encoding((colors,))
        less = TC.factor_membership_proof!(worker,ref,encoding,[(c,) for c in colors],[(c,) for c in goal])
        @assert TC.compute_has_value(less) && !less.value["entailed"]
        @assert only(less.binding) in setdiff(colors,goal)
        checked += 1
    end
    checked > 0 || error("No real comparable palette transitions")
    return (;game=source["game_id"],checked)
end

length(ARGS) >= 2 || error("Provide an absolute native factor-kernel path and public receipt directories")
kernel = abspath(first(ARGS))
config = (;compute=Dict("factor_kernel"=>kernel), learning=nothing, execution=Dict(), path=@__FILE__)
TC.with_compute(config) do workers
    for public in ARGS[2:end]
        println(check_factor(workers["factor_kernel"], public))
    end
end
