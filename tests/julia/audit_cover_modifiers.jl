# Frozen native menus. Each input line contains just the earlier training
# menu and a later holdout. No game state or generator ledger is written.
using TddESCat
const T=TddESCat
function compare_case(input)
    parent=T.cover_generator()
    train=T.modifier_inputs(input["train"],parent.definition;training=true)
    held=T.modifier_inputs(input["held"],parent.definition)
    base=T.cover_modifier()
    fit=T.fit_modifier(base,train,String[])
    if fit.status==:generated
        excluded=Set(g for root in fit.roots for g in root.row.groups)
        comparisons=[T.compare_modifiers(parent,base,fit.next,x) for x in held if isdisjoint(excluded,x.groups)]
        return (;fit,comparisons)
    end
    return (;fit,comparisons=[])
end
for line in eachline(first(ARGS))
    println(T.JSON.json(compare_case(T.parse_json(line))))
end
