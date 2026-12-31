# Shape normalization discards an origin per member. Recover only the
# discarded relative coordinates, after the same shape and command have
# required different answers. A global shift cancels on every column.
function part_refinement(model,peers,cells,command,old;limit=4096)
    colors=model.seed.colors
    n=length(colors)
    slots=Int[r.slot for r in peers]
    events=String[r.event for r in peers]
    locations=[r.positions for r in peers]
    current=Point[first(cells[c]) for c in colors]
    n>1 && all(r->r.command==command && length(r.parts)==length(r.positions)==n &&
        !any(isnothing,r.parts),peers) && issorted(slots) && allunique(slots) ||
        error("Unbound member positions")
    ops=NTuple{3,Int}[(i,j,k) for i in 1:n for j in i+1:n for k in 1:2]
    value(x,(i,j,k))=x[j][k]-x[i][k]
    input=[Int[value(p,op) for p in locations] for op in ops]
    query=Int[value(current,op) for op in ops]
    vectors=[r.parts for r in peers]
    labels=partition(vectors)
    states=Bool[allequal(r) for r in vectors]
    kinds=partition(states)
    !allequal(labels) && old==(!allequal(states) ? nothing : first(states)) ||
        error("No unresolved part displacement")
    precise=project(input,labels,query,events;limit)
    # Equivalent output partitions have the same complete proofs.
    shared=labels==kinds
    general=isnothing(old) && !shared ? project(input,kinds,query,events;limit) : nothing
    coarse=shared ? precise : general
    results=unique(vectors)
    parts=isnothing(precise.answer) ? nothing : results[precise.answer]
    conditional=!isnothing(old) ? old : isnothing(coarse.answer) ? nothing : unique(states)[coarse.answer]
    clash=!isnothing(parts) && !isnothing(conditional) && allequal(parts)!=conditional
    if clash
        parts=nothing
        conditional=old
    end
    # Only an observed collision in the entire relative language permits
    # opening absolute coordinates. A budget limit or absent query never
    # suffices. This wider, non-invariant answer stays observational.
    anchored=nothing
    if precise.status=="inseparable"
        wide=[copy(input); [Int[p[i][k] for p in locations] for i in 1:n for k in 1:2]]
        lookup=[query; Int[current[i][k] for i in 1:n for k in 1:2]]
        proof=project(wide,labels,lookup,events;limit)
        candidate=isnothing(proof.answer) ? nothing : results[proof.answer]
        anchored=(;proof,candidate,authority=false)
    end
    source=T.semantic_hash((model.id,colors,command,slots,events,locations,vectors,current))
    body=(;version=1,authority=false,source,events,ops,query,labels,kinds,old,precise,
        general,shared,clash,anchored)
    ref=T.semantic_hash((command,slots,conditional,parts,body))
    (;command,slots,conditional,parts,refinement=(;body...,ref))
end

function revised_outcome(p,known,parts,coupled,separate)
    r=p.refinement
    raw=Base.structdiff(r,(;r.ref))
    r.version===1 && !r.authority &&
        r.ref==T.semantic_hash((p.command,p.slots,p.conditional,p.parts,raw)) ||
        error("Changed part projection")
    absolute=isnothing(r.anchored) || isnothing(r.anchored.candidate) || !known ? nothing :
        r.anchored.candidate==parts
    (;r.ref,known,conditional=isnothing(r.old) ? coupled : nothing,positions=separate,absolute,authority=false)
end
