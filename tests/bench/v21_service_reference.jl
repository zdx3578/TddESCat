# Literal incidence of all offers, using the original group-per-leader calculation.
function explicit_incidence(offers,groups,ready,inputs,labels,duties)
    leaders=Int[]
    missing=BitSet[]
    for (i,p) in pairs(offers)
        p.question in ready || continue
        group=groups[T.action_key(p.action)]
        plan=T.planning_service(group,p,ready)
        served=Set(t.question for t in group if t.question in ready &&
            (!(hasproperty(t,:receipt_goal) || t.question in inputs.history) || t.question==p.question) &&
            (!hasproperty(t,:planning_service) || t.question in plan.questions))
        push!(leaders,i)
        push!(missing,BitSet(j for (j,d) in pairs(duties) if isdisjoint(labels[d],served)))
    end
    (;leaders,missing)
end
