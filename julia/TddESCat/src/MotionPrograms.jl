# A transformation acts on the source shape and the displacement at
# once. Match the whole normalized shape, then invert the member injection
# to recover the assignment. A matching bounding box alone is insufficient.
transform(p,swap,s,t)=swap ? (s*p[2],t*p[1]) : (s*p[1],t*p[2])
function maps(offsets)
    result=NamedTuple[]
    for swap in (false,true), s in (-1,1), t in (-1,1)
        raw=[transform(p,swap,s,t) for p in offsets]
        low=(minimum(first,raw),minimum(last,raw))
        perm=sortperm(raw;by=ordered)
        all(i->raw[perm[i]].-low==offsets[i],eachindex(perm)) || continue
        push!(result,(;swap,s,t,perm))
    end
    result
end

function transported(shape,rows,c,step)
    step==ZERO && return nothing
    candidates=Vector{Int}[]
    for f in maps(shape)
        for r in rows
            (r.command==c || isnothing(r.step) || transform(r.step,f.swap,f.s,f.t)!=step) && continue
            target=r.paint[f.perm]
            !isempty(candidates) && first(candidates)!=target && return nothing
            isempty(candidates) && push!(candidates,target)
        end
    end
    isempty(candidates) ? nothing : only(candidates)
end

# Keep the support and its internal assignment as different promises.
# A contradiction with a reuse rule affects that rule, not a previously
# established translation or a disjoint command.
function internal_program(model,rows,peers,c,body,step,mode)
    rigid=body.paint
    prior=last(peers).paint
    broken=findfirst(r->r.prior!=r.paint,peers)
    changed=findfirst(r->r.paint!=first(peers).paint,peers)
    cross=mode=="no_opportunity" ? nothing : transported(model.seed.offsets,rows,c,step)
    permits=String[]
    isnothing(broken) && push!(permits,"identity")
    isnothing(changed) && push!(permits,"repeat")
    isnothing(cross) || push!(permits,"transport")
    # Only a previous, independent command can support the symmetry.
    # With a counterexample to identity prefer still-compatible results.
    method,paint=if mode=="no_failure"
        ("identity",rigid)
    elseif !isnothing(cross) && isnothing(changed) && cross==prior
        ("transport",cross)
    elseif !isnothing(cross) && (isnothing(broken) && cross!=rigid ||
            isnothing(changed) && cross!=prior)
        ("disagreement",nothing)
    elseif isnothing(broken)
        ("identity",rigid)
    elseif isnothing(changed)
        ("repeat",prior)
    elseif !isnothing(cross)
        ("transport",cross)
    else
        ("missing_transform",nothing)
    end
    (;method,paint,permits,prior,cross,broken=isnothing(broken) ? nothing : peers[broken].slot,
        changed=isnothing(changed) ? nothing : peers[changed].slot)
end

# The direction/distance program is revised only on the non-stationary
# subdomain. A counterexample here must not erase a valid movement guard.
function displacement_program(d,model,peers,body,nominal)
    moving=[r for r in peers if r.step!=ZERO]
    length(moving)>=2 && !allequal(r.step for r in moving) || return nothing
    steps=unique(Point[r.step for r in moving])
    raw=[past_variables(d,model,r,nominal,2) for r in moving]
    now=variables(d.frame,body,nominal,2)
    columns=[[v[i] for v in raw] for i in eachindex(now.ops)]
    answers=Int[findfirst(==(r.step),steps) for r in moving]
    p=project(columns,answers,now.values,[r.event for r in moving])
    (;steps,slots=[r.slot for r in moving],now.ops,p.status,p.aliases,p.alternatives,
        p.checked,p.conflict,p.omitted,
        answer=isnothing(p.answer) ? nothing : steps[p.answer])
end

function predict(d,model,rows,body,command,mode)
    peers=[r for r in rows if r.command==command && !isnothing(r.step)]
    isempty(peers) && return nothing
    seed=model.seed
    if seed.kind=="anchor"
        i=findfirst(r->r.step!=ZERO,peers)
        isnothing(i) && return nothing
        nominal=peers[i].step
    else
        nominal=last(peers).step
    end
    guard=motion=assignment=nothing
    step=nominal
    moves=nominal!=ZERO
    if seed.kind=="anchor" && mode!="no_failure"
        guard=conditions(d,model,rows,body,nominal)
        if !isnothing(guard)
            moves=isnothing(guard.answer) ? nothing : guard.answer==2
            step=isnothing(moves) ? nothing : moves ? nominal : ZERO
        end
        if moves===true
            motion=displacement_program(d,model,peers,body,nominal)
            isnothing(motion) || (step=motion.answer)
        end
    elseif seed.kind=="union"
        assignment=internal_program(model,rows,peers,command,body,nominal,mode)
    end
    paint=isnothing(assignment) ? body.paint : assignment.paint
    trace=transfer(d.frame,body,nominal)
    outside=trace.outside
    # A visible support cannot certify the off-screen portion of a move.
    if !isempty(outside)
        moves=step=nothing
    elseif !isnothing(step) && step!=nominal && !isempty(transfer(d.frame,body,step).outside)
        step=nothing
    end
    failure=!isnothing(guard) || !isnothing(motion) ||
        (!isnothing(assignment) && !isnothing(assignment.broken))
    # This ballot concerns one purpose at a time. A discredited rule is
    # still a baseline for measurement but must not buy another experiment.
    alternatives=Any[]
    purpose="none"
    if !isnothing(assignment)
        purpose="assignment"
        "identity" in assignment.permits && push!(alternatives,body.paint)
        "repeat" in assignment.permits && push!(alternatives,assignment.prior)
        "transport" in assignment.permits && push!(alternatives,assignment.cross)
    elseif !isnothing(motion) && motion.status=="disagreement"
        purpose="displacement"
        for a in motion.alternatives
            isnothing(a.answer) || push!(alternatives,motion.steps[a.answer])
        end
    elseif !isnothing(guard)
        purpose="moves"
        for a in guard.alternatives
            isnothing(a.answer) || push!(alternatives,a.answer==2)
        end
    end
    # For singleton predictions with coincident answers folded, every
    # realised value preserves at most one class plus all unknowns.
    guaranteed=isempty(outside) ? max(0,length(unique!(alternatives))-1) : 0
    (;command,nominal,moves,step,paint,guard,motion,assignment,outside,
        entering=trace.entering,leaving=trace.leaving,failure,purpose,guaranteed)
end

function plan(d,commands,groups,invalid;mode="full",remaining=2,protected=false,clock="consensus",rebuild=nothing,refine_parts=true)
    issued=Set{Command}()
    candidates=Command[]
    for c in commands
        (c in issued || !D.legal(c)) && continue
        push!(issued,c)
        push!(candidates,c)
    end
    m=history!(d)
    cells=layers(d.frame)
    models=NamedTuple[]
    trial=best=nothing
    before=d.before
    for model in m.models
        (;id,seed)=model
        roots=Int[i for i in model.roots if m.events[i] ∉ invalid && model.origins[i].ref ∉ invalid]
        start=isempty(roots) ? typemax(Int) : first(roots)
        born=isempty(roots) ? nothing : m.events[start]
        evidence=get(model.origins,start,nothing)
        seed=get(model.rebindings,start,seed)
        source=bind(seed,d.frame,cells)
        rows=[r for r in model.rows if r.slot>=start && r.event ∉ invalid]
        state=isempty(roots) || id in invalid ? "withdrawn" :
            isnothing(source) ? "unbound" : "ready"
        slots=[r.slot for r in rows]
        coupling=state=="withdrawn" ? nothing : decompose(model,cells,candidates,invalid,start,mode;refine_parts)
        predictions=NamedTuple[]
        if state=="ready"
            known=Set(r.command for r in rows)
            for (j,c) in pairs(candidates)
                c in known || continue
                call=predict(d,model,rows,source,c,mode)
                isnothing(call) && continue
                push!(predictions,call)
                call.guaranteed>0 && remaining>1 && !protected &&
                    mode ∉ ("shadow","no_retention","no_discovery") &&
                    (call.failure ? mode!="no_failure" : mode!="no_opportunity") || continue
                sources=String[r.event for r in rows]
                isempty(sources) && continue
                origins=[T.confirmation_group(groups,e) for e in sources]
                all(!isnothing,origins) && length(unique(origins))>=2 || continue
                score=(-call.guaranteed,length(seed.offsets),j,id)
                !isnothing(best) && best<=score && continue
                problem=T.semantic_hash((d.anchor,id,c))
                binding=T.semantic_hash((before,problem,slots,sources,evidence,call))
                trial=(;problem,binding,id,command=c,call.guaranteed,kind=call.purpose,
                    sources,proof_paths=[copy(sources)],forecast=NTuple{5,Int}[])
                best=score
            end
        end
        compose_calls!(predictions,d,model,rows,source,roots,invalid,mode,clock,rebuild)
        push!(models,(;id,born,roots,evidence,seed,state,slots,coupling,predictions))
    end
    trial=refine_guard_trial(trial,models,d.anchor,before,invalid)
    (;version=VERSION,control=false,models,trial)
end

# Issue one complete image at most. Equal full predictions can survive
# independent withdrawals, so keep their source sets as separate paths.
function commitment(plan,command)
    plan.version==VERSION && plan.control===false && D.legal(command) || error("Invalid image request")
    options=NamedTuple[]
    for model in plan.models, call in model.predictions
        call.command==command || continue
        c=get(call,:composition,nothing)
        isnothing(c) && continue
        c.status=="disagreement" && return nothing
        c.status=="defined" && !isempty(c.sources) || continue
        item=(;model.id,c.ref,c.forecast,c.sources,refs=get(c,:refs,String[]))
        push!(options,hasproperty(c,:corrected) ? merge(item,(;decomposition=decomposition(c))) : item)
    end
    isempty(options) && return nothing
    allequal(x.forecast for x in options) || return nothing
    paths=unique([copy(x.sources) for x in options])
    sources=unique!(reduce(vcat,paths;init=String[]))
    id=first(options).id
    forecast=copy(first(options).forecast)
    binding=T.semantic_hash((command,[(o.id,o.ref) for o in options],forecast,paths))
    witnesses=map(options) do o
        item=(;o.id,o.ref,sources=copy(o.sources),refs=copy(o.refs))
        hasproperty(o,:decomposition) ? merge(item,(;decomposition=deepcopy(o.decomposition))) : item
    end
    (;id,binding,kind="composition",sources,proof_paths=paths,forecast,witnesses)
end

# Collapse only the unconditional co-motion assertion, keeping each
# component and every still-supported command. Material is observed at
# the old boundary. The new displacement supplies a constraint, never a
# switch usable on this receipt.
function split_problem(seed,parts)
    length(parts)>1 && all(!isnothing,parts) && !allequal(parts) || return nothing
    n=length(parts)
    groups=partition(parts)
    separate=Point[]
    protect=Point[]
    edges=NTuple{3,Int}[]
    for i in 1:n, j in i+1:n
        push!(groups[i]==groups[j] ? protect : separate,(i,j))
        push!(edges,(i,j,length(edges)+1))
    end
    # This graph is complete and every link has its own guard. All
    # inter-class links are forced by their one-edge paths. Verify that
    # removing just these links satisfies the entire graph, without growing
    # its power set. Leave general graphs to repair_links.
    cut=[g for (i,j,g) in edges if groups[i]!=groups[j]]
    retained=[(i,j,0) for (i,j,g) in edges if groups[i]==groups[j]]
    check=repair_links(n,retained,separate,protect)
    check.status=="complete" && check.solutions==[Int[]] || error("Failed component partition")
    split=(;status="complete",checked=1,first_path=(;ends=first(separate),path=[first(cut)]),solutions=[cut])
    (;colors=seed.colors,edges,separate,protect,split)
end

function assess(row,command,before,after,left,right)
    (;seed)=row
    support_id(seed)==row.id || error("Changed motion member")
    source=bind(seed,before,left)
    parts=displacements(seed,left,right)
    coupling=component_outcome(row.coupling,command,parts)
    (isnothing(source) || row.state!="ready") && return (;row.id,status=row.state,coupling)
    target=bind(seed,after,right)
    actual=isnothing(target) ? nothing : target.origin.-source.origin
    loss=isnothing(actual) ? split_problem(seed,parts) : nothing
    matching=filter(p->p.command==command,row.predictions)
    group=isnothing(target) ? "lost_support" : target.paint==source.paint ? "rigid" : "rearranged"
    outcome=(;row.id,group,actual,parts,loss,coupling)
    isempty(matching) && return (;outcome...,status="unseen_command")
    p=only(matching)
    trace=transfer(before,source,p.nominal)
    trace.entering==p.entering && trace.leaving==p.leaving && trace.outside==p.outside ||
        error("Changed displacement projection")
    assignment=p.assignment
    assigned=isnothing(p.paint) || isnothing(target) ? nothing : p.paint==target.paint
    moves=isnothing(actual) || isnothing(p.moves) ? nothing : p.moves==(actual!=ZERO)
    position=isnothing(p.step) ? nothing : p.step==actual
    correct=isnothing(position) || isnothing(p.paint) ? nothing : position && assigned===true
    rigid=actual==p.nominal && target.paint==source.paint
    repeat=isnothing(assignment) ? nothing : actual==p.nominal && target.paint==assignment.prior
    cross=isnothing(assignment) || isnothing(assignment.cross) ? nothing :
        actual==p.nominal && target.paint==assignment.cross
    failed=isnothing(target) ? "support" : moves===false ? "condition" :
        position===false ? "displacement" : assigned===false ? "assignment" : nothing
    status=!isnothing(failed) ? "refuted" : isnothing(correct) ? "unknown" : "supported"
    details=(;outcome...,status,moves,position,assigned,correct,rigid,repeat,cross,failed)
    hasproperty(p,:composition) ? merge(details,(;composition=score_image(p.composition,before,after))) : details
end

function measure(plan,command,before,frames)
    plan.version==VERSION && plan.control===false && !isempty(frames) && D.legal(command) ||
        error("Invalid movement commitment")
    after=last(frames)
    left=layers(before)
    right=layers(after)
    details=[assess(r,command,before,after,left,right) for r in plan.models]
    rows=bridges(before,frames)
    measured=(;details,bridges=rows)
    isempty(rows) ? measured : merge(measured,(;recovery=bridge_evidence(before,frames,rows)))
end

# For restoration, compare a frozen request with a fresh expansion from
# immutable public rows. No model index, answer cache or present receipt is
# shared with the reconstruction.
function reissue(frozen,d,commands,groups,invalid;kwargs...)
    prefix=(;d.anchor,d.before,d.frame,d.samples,motion=Dict{String,NamedTuple}())
    expected=plan(prefix,commands,groups,invalid;kwargs...)
    frozen==expected && T.semantic_hash(frozen)==T.semantic_hash(expected) ||
        error("Changed movement prediction, site or dependency")
    true
end
