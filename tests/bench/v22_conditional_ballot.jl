# Two actual agenda calls on the same restricted menu. Nothing is frozen as
# a signed decision because only the independent traversal advances the path.
function coverage_ballot(route,commands,remaining)
    hasproperty(route,:purpose) && error("A diagnostic comparison cannot cast a ballot")
    base=(;action=G.action(first(commands)),reason="coverage")
    run(offers)=T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,conditional=false,
        continuing_contact=false,object_probes=false,generated_offers=offers,compatible_service_votes=true,
        remaining_actions=remaining,source_routes=true)
    without=T.action_key(run(()).choice.action)
    without==first(commands) || error("Lost coverage baseline")
    ranking=run(route.offers)
    selected=T.action_key(ranking.choice.action)
    selected in commands || error("Out-of-scope selection")
    (!isnothing(route.offer) && route.offer.command==selected || selected==without) ||
        error("Choice did not come from the original two sources")
    (;without,selected,changed=without!=selected,ranked=length(ranking.ranking_ready),
      candidates=length(ranking.candidates),served=length(ranking.served))
end
