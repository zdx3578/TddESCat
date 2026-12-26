# Offline verification of already-dispatched public prefixes. The learner
# never receives these cases or any future frame.
using TddESCat, CodecZlib
const T=TddESCat
const N=T.NativeActionCategory

function select_native(access,columns)
    answer=N.goal_fiber(access,columns)
    answer.native || error("Missing native goal preimage")
    answer.selected
end

# Bind the independently enumerated dispatches and receipts on the complete
# pre-action reference and command. Block by occurrence to bound the pullback.
function bind_public!(rows)
    total=0
    for i in 1:32:length(rows)
        entries=@view rows[i:min(i+31,end)]
        left=[(r["game"],r["ctrl"]["before"],Tuple(r["ctrl"]["issued"])) for r in entries]
        right=[(r["game"],r["event"]["before_ref"],T.action_key(r["event"]["action"])) for r in entries]
        allunique(left) || error("Repeated dispatch in a block")
        order=sortperm(right)
        id=Dict(key=>k for (k,key) in enumerate(left))
        proof=N.binding_proof(invperm(order),collect(eachindex(left)),[id[right[k]] for k in order])
        total+=length(proof.agreement)
    end
    total==length(rows) || error("Incomplete command pullback")
    total
end

function permitted(menu,cmd,frame)
    first(cmd) in menu && (first(cmd)==6 ?
        0<=cmd[2]<size(frame,2) && 0<=cmd[3]<size(frame,1) :
        cmd[2]==cmd[3]==-1)
end

pixel(image,p)=Int(image[p[2]+1,p[1]+1])
function inspect_step(r,plan)
    prior=r["before"]["action_input"]
    prior_action=Dict("id"=>prior["id"])
    if prior["id"]==6
        for k in ("x","y")
            prior_action[k]=prior["data"][k]
        end
    end
    event=r["event"]
    game=r["game"]
    a=T.validate_response(codeunits(T.JSON.json(r["before"])),game,nothing,prior_action)
    b=T.validate_response(codeunits(T.JSON.json(r["after"])),game,a.guid,event["action"])
    boundary=T.receipt_query_boundary(a,b)
    String(boundary.history)==r["result"]["boundary"] || error("Misclassified control boundary")
    advanced=boundary.advanced
    frame=boundary.history==:level_boundary ? first(b.frames) : last(b.frames)
    before=last(a.frames)
    key=T.action_key(event["action"])
    step=r["ctrl"]["step"]
    path=plan["path"]
    command=plan["bindings"][path[step]]
    Tuple(command)==key && permitted(r["before"]["available_actions"],key,before) ||
        error("Dispatch outside the frozen binding")
    size(frame)==Tuple(plan["extent"]) || error("Incomparable member domain")
    question=plan["question"]
    roles=get(question,"components",[question])
    anchors=plan["sites"]
    values=[pixel(frame,p) for p in anchors]
    expected=plan["steps"][step]["values"]
    readings=[findall(==(c["color"]),values) for c in roles]
    observed=reduce(vcat,readings)
    targets=Int.(question["targets"])
    assigned=all(length(x)==length(role["start"]) for (x,role) in zip(readings,roles))
    members=N.Match[]
    structure=N.Match[]
    references=N.Match[]
    prior_members=N.Match[]
    for (j,group) in pairs(plan["members"]),p in group
        actual=pixel(frame,p)
        push!(members,(expected[j],actual))
        push!(prior_members,(pixel(before,p),actual))
        push!(structure,(values[j],actual))
    end
    for role in roles,ref in role["refs"],p in ref["pixels"]
        push!(references,(get(ref,"color",role["color"]),pixel(frame,p)))
    end
    missed=count(!,N.equalize(members))
    changed=count(!,N.equalize(prior_members))
    intact=all(N.equalize(structure))
    refs=all(N.equalize(references))
    function same_sites(other)
        assigned && length(other)==length(observed) && all(N.equalize(collect(zip(Int.(other),observed))))
    end
    projected=same_sites(plan["trace"][step])
    reached=same_sites(targets)
    ok=refs && intact && projected && missed==0
    # This is conditional feasibility in the frozen model. No unissued
    # action is counted as a successful intervention.
    hold=nothing
    next=nothing
    if boundary.history==:continuous && ok
        allowed=Bool[permitted(b.available_actions,cmd,frame) for cmd in plan["bindings"]]
        moves=[Int.(m) for m in plan["moves"]]
        length(moves)==length(allowed) && all(m->length(m)==length(values) && isperm(m),moves) ||
            error("Invalid movement")
        predictions=[reduce(vcat,[sort(m[read]) for read in readings]) for m in moves]
        if !reached && step<length(path)
            want=plan["trace"][step+1]
            follow=select_native(allowed,[Int.(p.==want) for p in predictions])
            next=path[step+1] in follow
        end
        if reached
            choices=select_native(allowed,[[Int.(p.==targets);Int(values!=values[m])]
                                           for (p,m) in zip(predictions,moves)])
            hold=plan["bindings"][choices]
        end
    end
    # Only reads already present in the original plan. Occurrence counts
    # and game identifiers are never offered to the distinction solver.
    features=(length(anchors),length(plan["moves"]),length(targets),length(roles),
        minimum(length,plan["members"]),sum(length(ref["pixels"]) for role in roles for ref in role["refs"];init=0))
    (;game,origin=r["origin"],number=r["number"],step,progress=(a.levels_completed,b.levels_completed),
        event=event["event_id"],id=plan["id"],role=question["relation"],key,
        length=length(path),missed,changed,intact,refs,assigned,projected,reached,advanced,ok,hold,next,
        binding=(targets,command),features,move=plan["moves"][path[step]],
        scheduled=plan["trace"][step]==targets)
end

# On a consecutive, newly issued plan, use the previous binding as an
# independent test of the old model. A missing successor is not a failure.
function adjoining(rows,traces,plans)
    receipts=NamedTuple[]
    for i in 1:length(rows)-1
        t,following=traces[i],traces[i+1]
        isnothing(t.hold) && continue
        r=rows[i+1]
        t.game==following.game && following.step==1 && r["event"]["before_ref"]==t.event || continue
        rows[i]["event"]["response_blob"]==r["event"]["dispatch"]["before_response"] ||
            error("Changed boundary input")
        plan=plans[(t.game,t.origin)]
        cmd=collect(following.key)
        k=findfirst(==(cmd),plan["bindings"])
        isnothing(k) && continue
        q=plan["question"]
        roles=get(q,"components",[q])
        frames=r["after"]["frame"]
        # The later board is outside the original goal's time domain.
        windows=following.advanced ? frames[1:1] : frames
        targets=N.Match[]
        errors=0
        for (j,window) in pairs(windows)
            image=T.matrix_frame(window)
            size(image)==Tuple(plan["extent"]) || error("Incomparable hold")
            for role in roles
                for slot in role["targets"],p in plan["members"][slot]
                    push!(targets,(role["color"],pixel(image,p)))
                end
                for ref in role["refs"],p in ref["pixels"]
                    push!(targets,(get(ref,"color",role["color"]),pixel(image,p)))
                end
            end
            if j==length(windows)
                values=plan["steps"][t.step]["values"]
                predicted=N.Match[(values[a],pixel(image,p)) for (a,b) in pairs(plan["moves"][k])
                                   for p in plan["members"][b]]
                errors=count(!,N.equalize(predicted))
            end
        end
        predicted=all(role->sort(Int.(plan["moves"][k][Int.(role["targets"])]))==role["targets"],roles)
        push!(receipts,(;input=i,command=cmd,windows=length(windows),predicted,nontrivial=cmd in t.hold,
            maintained=all(N.equalize(targets)),errors,following.advanced))
    end
    receipts
end

function partition(rows,key,read,successor)
    inputs=N.labels(map(key,rows))
    q=N.projection(inputs,N.labels(map(read,rows)),N.labels(map(successor,rows)))
    origins=Dict{Int,Set{Tuple{String,Int}}}()
    for (id,row) in zip(inputs,rows)
        push!(get!(Set{Tuple{String,Int}},origins,id),(row.game,row.origin))
    end
    (;q.blocks,q.classes,q.common,q.conflicts,q.representative,q.failed,
        multiple_plans=count(v->length(v)>1,values(origins)))
end

# Neither branch predicts the receipt being reviewed. Ask which
# pre-dispatch distinctions separate a particular pair of outcomes, and
# keep identical inputs with both signs explicitly unresolved.
function distinguish(name,rows,positive)
    role=N.labels([r.role for r in rows])
    p=T.AdjacentEffects.Revision()
    for (i,r) in pairs(rows)
        push!(positive(r) ? p.accepted : p.rejected,(role[i],r.features...))
    end
    if isempty(p.accepted) || isempty(p.rejected)
        return (;name,observations=length(rows),answer=nothing)
    end
    mask,pairs_count,unknown=only(N.solve([p]))
    (;name,observations=length(rows),answer=(;mask,pairs_count,unknown))
end

function verify(input,output)
    rows=open(input) do source
        stream=GzipDecompressorStream(source)
        [T.parse_json(line) for line in eachline(stream)]
    end
    isempty(rows) && error("Empty control history")
    N.with_backend(N.contract()) do
        N.begin_dispatch!()
        bound=bind_public!(rows)
        plans=Dict{Tuple{String,Int},Any}()
        traces=NamedTuple[]
        for r in rows
            ctrl=r["ctrl"]
            key=(r["game"],r["origin"])
            if ctrl["step"]==1
                haskey(plans,key) && error("Reused origin")
                plans[key]=ctrl["plan"]
            else
                last(traces).id==ctrl["id"] && last(traces).step+1==ctrl["step"] &&
                    last(traces).event==ctrl["before"] && last(traces).next===true ||
                    error("Unverified continuation")
            end
            plan=plans[key]
            plan["id"]==ctrl["id"] || error("Changed plan")
            push!(traces,inspect_step(r,plan))
        end
        reached=select_native(trues(bound),[Int[r.refs,r.intact,r.assigned,r.reached] for r in traces])
        supported=select_native([r.ok for r in traces],[Int[r.reached,r.advanced] for r in traces])
        missed=select_native([r.ok for r in traces],[Int[r.reached,!r.advanced] for r in traces])
        continued=select_native([r.ok for r in traces],[Int[r.next===true] for r in traces])
        valid=filter(r->r.ok,traces)
        # Test nested hypotheses. A perfect fit with no shared inputs has
        # no generalization evidence, so always report support counts.
        coarse(r)=r.reached
        role(r)=(r.reached,r.role)
        structure(r)=(role(r),r.features[1:3])
        local_binding(r)=(structure(r),r.game,first(r.progress),r.binding)
        answer(r)=r.advanced
        # Existence of a nontrivial holding command is comparable across
        # games. Indices into different command tables are not.
        successor(r)=(r.next,isnothing(r.hold) ? nothing : !isempty(r.hold))
        diagrams=[partition(valid,k,answer,successor) for k in (coarse,role,structure,local_binding)]
        # These keys use only the frozen input. A repeated binding within a
        # single plan does not demonstrate transfer to a different plan.
        command_shape(r)=(r.role,r.key,r.features[1:3])
        transport(r)=(command_shape(r),r.move,first(r.binding))
        scheduled(r)=(transport(r),r.scheduled)
        symptom(r)=(r.refs,r.intact,r.projected,iszero(r.missed),r.advanced)
        before=[partition(traces,k,symptom,successor) for k in (command_shape,transport,scheduled)]
        distinctions=[distinguish(:progress,filter(r->r.reached,valid),r->r.advanced),
            distinguish(:members,filter(r->r.refs,traces),r->r.ok)]
        followups=adjoining(rows,traces,plans)
        full=[Base.structdiff(t,(;binding=nothing,features=nothing,move=nothing,scheduled=nothing)) for t in traces]
        w=N.CHANNEL[]
        T.atomic_json(output,(;schema=1,scope=:observed_public_prefixes,identity=w.identity,
            source=T.content_hash(read(input)),certificate=N.certificate(),distinctions,
            bound,plans=length(plans),reached,supported,missed,continued,diagrams,before,followups,steps=full))
        println("bindings=",bound," plans=",length(plans)," progress=",length(supported),
            " no_progress=",length(missed)," model_continuations=",length(continued))
    end
end
verify(ARGS...)
