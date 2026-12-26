# Extra state is demanded by local condition readers, never by all
# screen colours. Unknown future count or moving outside pixels stop only
# the affected edges. Prior bindings and interior reads can be transported.
function guard_context(history,model,frame,menu,projection)
    isempty(projection.fields) && return nothing
    sites=projection.required
    carried=filter(<=(4),projection.fields)
    code=Dict(p=>i for (i,j) in pairs(sites) for p in model.members[j])
    cols=Dict(j=>i for (i,j) in pairs(sites))
    pull=[[cols[inv[j]] for j in sites] for inv in invperm.(getproperty.(model.maps,:move))]
    initial=Int[A.pixel(frame,model.sites[j]) for j in sites]
    prior=A.condition_values(history,length(history.events)+1,frame,menu,Pixel[])
    append!(initial,(prior[f] for f in carried))
    variable=any(p->!haskey(code,p) && haskey(history.leader,p),projection.external)
    variable && push!(initial,1)
    function advance(i,extra)
        law=model.rules[i]
        guard=law.guard
        if !isnothing(guard)
            function read(field)
                if field<=4
                    index=findfirst(==(field),carried)
                    return isnothing(index) ? 0 : extra[length(sites)+index]
                elseif field==5
                    return prior[field]
                end
                field-5<=length(guard.points) || return -1
                p=guard.points[field-5]
                haskey(code,p) && return extra[code[p]]
                variable && last(extra)==0 && haskey(history.leader,p) && return -2
                A.pixel(frame,p)
            end
            row=ntuple(f->iszero(guard.revision.mask & (1<<(f-1))) ? 0 : read(f),7)
            (-2 in row || !A.permits(guard.revision,row)) && return nothing
        end
        result=extra[pull[i]]
        for field in carried
            push!(result,field<=3 ? law.command[field] : -2)
        end
        variable && push!(result,0)
        result
    end
    (;initial,advance)
end

function long_answer(model,question,path)
    if length(path)*length(question.start)>4096
        if all(op->op.alternatives==1,model.maps)
            state=copy(question.start)
            for i in path
                state=model.maps[i].move[state]
            end
            yes=canonical(question,state)==question.targets
            return (;status=yes ? :yes : :no,work=length(path),yes=yes ? "1" : "0",
                no=yes ? "0" : "1",remaining="0")
        end
        total=prod(m->m.alternatives,model.maps;init=big(1))
        return (;status=:pending,work=0,yes="0",no="0",remaining=string(total))
    end
    prefix_proof(model,question,path)
end

function project_plan(history,model,frame,menu,question;limit=SLOT_SEARCH_LIMIT)
    projection=dependency_projection(history,model,frame,menu,question)
    context=guard_context(history,model,frame,menu,projection)
    width=length(question.start)+(isnothing(context) ? 0 : length(context.initial))
    cap=max(1,min(limit,div(SLOT_SEARCH_LIMIT,width)))
    started=time_ns()
    result=solve_inverse(model,question,context;limit=cap)
    footprint=result.status=="reached" ? sum(length,model.members)*length(result.path) : 0
    search=merge(result,(;cap,width,footprint,elapsed_ns=Int(time_ns()-started)))
    (;projection,search)
end

# Never enumerate the Cartesian product of all perfect matchings. One
# swap that moves a marked source across its class gives a concrete rival.
# The partial matching search settles unanimity separately. A sample of
# rivals is a lower bound on the number of distinguishable policies.
function rival_bindings(model,question;limit=16)
    start=Dict(i=>role for (role,group) in enumerate(components(question)) for i in group.start)
    result=NamedTuple[]
    for (index,op) in pairs(model.maps)
        op.alternatives==1 && continue
        for b in op.blocks
            marked=findfirst(i->haskey(start,i),b.sources)
            isnothing(marked) && continue
            c=b.sources[marked]
            unmarked=findfirst(i->get(start,i,0)!=start[c],b.sources)
            isnothing(unmarked) && continue
            a=b.sources[unmarked]
            other=copy(op.move)
            other[a],other[c]=other[c],other[a]
            push!(result,(;index,a,c,move=other))
            length(result)>=limit && return result
        end
    end
    result
end

function discriminations(model,question,paths,projection;limit=2048)
    candidates=first.(paths)
    identifiers=Dict{Vector{Int},Int}()
    classes=Vector{Vector{Union{Nothing,Tuple{Int,Int}}}}()
    evidence=NamedTuple[]
    work=0
    function register(ops,alternative)
        row=Union{Nothing,Tuple{Int,Int}}[]
        for (i,key) in pairs(candidates)
            if !isempty(projection.fields)
                push!(row,nothing)
                continue
            end
            positions=canonical(question,ops[key][question.start])
            value=get!(identifiers,positions,length(identifiers)+1)
            if isnothing(alternative)
                next=length(paths[i])==1 ? 0 : paths[i][2]
            elseif positions==question.targets
                next=0
            elseif work>=limit
                push!(row,nothing)
                continue
            else
                laws=[(;model.sites,move) for move in ops]
                result=shortest_slot_path(model.sites[positions],model.sites[question.targets],laws;
                    measured=true,limit=max(1,limit-work),classes=site_classes(model,question,positions))
                work+=result.states
                if result.status!="reached"
                    push!(row,nothing)
                    continue
                end
                next=first(result.path)
            end
            push!(row,(value,next))
        end
        push!(classes,row)
        push!(evidence,isnothing(alternative) ? (;key=:preferred) :
            (;key=:exchange,alternative.index,alternative.a,alternative.c))
    end
    moves=getproperty.(model.maps,:move)
    register(moves,nothing)
    variants=[moves]
    for alt in rival_bindings(model,question)
        other=copy(moves)
        other[alt.index]=alt.move
        register(other,alt)
        push!(variants,other)
    end
    reads=sort!([(;id,positions) for (positions,id) in identifiers];by=r->r.id)
    control=if length(variants)>1 && isempty(projection.fields) &&
            any(row->row!=first(classes),classes)
        # Guarantees below are scoped to the named competitors. They are
        # not a substitute for an exact test over every matching.
        budget=max(1,div(limit,3))
        (;possible=scope_answer(binding_control(variants,question;mode=:possible,limit=budget)),
            feedback=scope_answer(binding_control(variants,question;mode=:feedback,limit=budget)),
            frozen=scope_answer(binding_control(variants,question;mode=:frozen,limit=budget)))
    end
    (;classes,reads,evidence,work,scope=:tested_bindings,control)
end

function worker_selection(worker,before,input)
    isnothing(worker) && return (;status=:unavailable,elapsed_ns=0,input,result=nothing)
    started=time_ns()
    reply=compute_request!(worker,before,"common_experiment",input)
    elapsed_ns=Int(time_ns()-started)
    # A worker returning unknown cannot buy a service turn.
    available=compute_has_value(reply)
    result=if available
        raw=reply.value
        timing=if haskey(raw,"timing")
            data=raw["timing"]
            (;role=Int(data["role"]),site=Int(data["site"]),best=Int(data["best"]),
                count=String(data["count"]),at=Int.(data["at"]))
        end
        (;selected=Int(raw["selected"]),tied=Int.(raw["tied"]),classes=Int(raw["classes"]),
          separated=Int.(raw["separated"]),unknown=Int.(raw["unknown"]),timing,
          traces=isnothing(raw["traces"]) ? nothing :
            [[Int.(state) for state in trace] for trace in raw["traces"]])
    end
    (;status=available ? :completed : Symbol(reply.execution_status),elapsed_ns,
        worker.generation,worker.pin,scope=reply.requested_scope,input,result,
        read_dependencies=reply.read_dependencies,detail=reply.detail,
        input_bytes=sizeof(JSON.json(input)),result_bytes=sizeof(JSON.json(result)))
end

function reach_request(model,question,search,projection,prior)
    paths=search.paths
    debate=discriminations(model,question,paths,projection)
    bindings=getproperty.(model.rules,:command)
    actions=bindings[first.(paths)]
    proof=(;moves=getproperty.(model.maps,:move),initial=question.start,question.targets,bindings,paths,
        sizes=role_sizes(question))
    if search.method==:inverse && !isnothing(search.preference)
        proof=merge(proof,(;inverse=search.frontier))
    end
    input=(;actions,costs=length.(paths),changes=[count(i->action[i]!=prior[i],1:3) for action in actions],
        predictions=debate.classes,supported=!isempty(question.supported) && isempty(question.negatives),proof)
    (;input,debate)
end

function selected_purpose(question,search,backend,trace)
    (;input,result)=backend
    i=result.selected
    timing=result.timing
    without=argmin(j->(input.supported ? input.costs[j] : 0,-result.separated[j],
        input.costs[j],input.changes[j],j),eachindex(input.costs))
    stable=if !isnothing(timing)
        (;role,site)=timing
        relation=only(r for r in search.relations if r.site==site && r.role==role)
        (timing.best,timing.count)==(relation.stable.at,relation.stable.count) ||
            error("worker and inverse graph disagree about earliest stable coverage")
        test=only(t for t in role_targets(question) if t.site==site && t.role==role)
        t=timing.at[i]
        state=iszero(t) ? question.start : trace[t]
        covers(state,test) && all(s->covers(s,test),view(trace,t+1:length(trace))) ||
            error("lost stable coverage in selected prefix")
        (;role,site,at=t,state,remaining=length(trace)-t,first=relation.first,
            best=timing.best,earliest_count=timing.count,from=:preferred_model,
            requirement=:soft,window=:endpoint)
    end
    (;method=search.method,search.scope,search.count,search.distance,stable,
        without=input.actions[without],changed_first=without!=i,
        baseline=search.baseline,changed_order=input.proof.paths[i]!=search.baseline,
        unit=:public_command)
end

function check_projection(model,question,steps,trace)
    length(steps)==length(trace) || error("short projection trace")
    for (step,expected) in zip(steps,trace)
        observed=projected_occupancy(question,step.values)
        observed==expected || error("concretization differs from worker projection")
    end
    last(trace)==question.targets || error("goal differs from projected outcome")
    true
end


function legal_bindings(menu,scene)
    result=Dict{Command,Any}()
    for id in menu
        if 1<=id<=5
            result[(id,-1,-1)]=nothing
        elseif id==6
            for candidate in scene
                p=candidate.point
                all(v->0<=v<64,p) || continue
                any(x->x[1:2]==p,candidate.support) || continue
                result[(6,p...)]=candidate
            end
        end
    end
    result
end

# Only explicitly measured members of a currently admitted component can
# be rebound. They stay separate from the ordinary measurement menu.
function measured_members!(owners,center,support,points)
    for cell in support
        p=cell[1:2]
        haskey(points,p) && p!=center[2:3] && (owners[points[p]]=center)
    end
end

function observed_coordinates(history,bindings;repeated=false)
    owners=Dict{Command,Command}()
    points=Dict(k[2:3]=>k for (k,pixels) in history.moved if
        first(k)==6 && !isempty(pixels) && !haskey(history.leader,k[2:3]))
    (length(points)>1 || (repeated && length(points)==1)) || return owners
    for (center,candidate) in bindings
        first(center)==6 && !isnothing(candidate) || continue
        measured_members!(owners,center,candidate.support,points)
    end
    owners
end

function representative_model(history,frame,menu,bindings;invalid=Set{String}(),binding_proof=nothing,
                              coordinates=Dict{Command,Command}(),shared=true,repeated=false)
    exact=A.common_model(history,frame,menu;bindings,include_ties=true,delayed=true)
    model=shared ? A.shared_binding_model(history,frame,menu,bindings,exact;invalid,binding_proof,coordinates,repeated) :
        merge(exact,(;certified=NamedTuple[],rejected=NamedTuple[]))
    for (i,op) in pairs(model.maps)
        isempty(op.move) || continue
        # A concrete extension permits asking a reachability question.
        # Its predictions remain conditional on that binding. Unresolved
        # ties may be executed for control only if every extension agrees.
        move=collect(eachindex(model.sites))
        for b in op.blocks
            move[b.sources]=b.targets
        end
        model.maps[i]=A.PositionMap(op.blocks,op.alternatives,move,A.directed_cycles(move),
            op.cost,:example)
    end
    model
end

function trial_key(history,command,frame)
    sites=history.signatures[command].sites
    (command,sites,[A.pixel(frame,p) for p in sites])
end

# A first nonempty observation can motivate another measurement without
# any geometric fixture or earlier progress. Commands with a fully known
# binding are not opened again for mere repetition.
function measurements(book,history,frame,bindings)
    result=NamedTuple[]
    for command in sort!(collect(keys(history.commands)))
        haskey(bindings,command) || continue
        signature=history.signatures[command]
        length(signature.sites)>=2 || continue
        ids=history.commands[command]
        rule=get(history.rules,command,nothing)
        if isnothing(rule)
            length(ids)==1 || continue
            support=A.balanced_support(signature.input,signature.output)
            length(support)>=2 || continue
            reason=:second_reading
        else
            rule.map.alternatives>1 || continue
            colors=[A.pixel(frame,p) for p in rule.sites]
            any(isnothing,A.consensus(rule.map,colors)) || continue
            support=rule.sites
            reason=:distinguish_sources
        end
        trial_key(history,command,frame) in book.attempted && continue
        push!(result,(;command,reason,latest=last(ids),count=length(support),
            sources=[history.events[t].change.event for t in ids]))
    end
    sort!(result;by=r->(r.reason!=:distinguish_sources,-r.latest,-r.count,r.command))
end

function measurement_plan(book,history,frame,bindings,worker,before,reports)
    options=measurements(book,history,frame,bindings)
    isempty(options) && return (;status=:no_question,reports)
    actions=getproperty.(options,:command)
    # A measurement without a deterministic forecast remains unknown.
    # No multiplicity of unobserved models becomes an information bonus.
    previous=last(history.events).change.command
    input=(;actions,costs=ones(Int,length(actions)),
        changes=[count(i->a[i]!=previous[i],1:3) for a in actions],
        predictions=[fill(nothing,length(actions))],supported=false,proof=nothing)
    backend=worker_selection(worker,before,input)
    isnothing(backend.result) && return (;status=:worker_unknown,backend,reports)
    selected=options[backend.result.selected]
    command=selected.command
    id=semantic_hash((before,command,selected.sources))
    (;status=:offered,command,backend,reports,purpose=selected.reason,
        id,selected.sources,plan=nothing,step=1,options,
        trial=trial_key(history,command,frame),debate=nothing)
end

function plan_for_question(history,model,frame,menu,question,before,worker;
        limit=SLOT_SEARCH_LIMIT,residual=nothing,prepared=nothing)
    (;projection,search)=isnothing(prepared) ? project_plan(history,model,frame,menu,question;limit) : prepared
    report=(;question,projection,search)
    search.status=="reached" && !isempty(search.path) || return (;status=:not_reached,report)
    search.footprint<=SLOT_SEARCH_LIMIT || return (;status=:concretization_budget,report)
    paths=search.paths
    prior=isempty(history.events) ? (0,-1,-1) : last(history.events).change.command
    (;input,debate)=reach_request(model,question,search,projection,prior)
    backend=worker_selection(worker,before,input)
    isnothing(backend.result) && return (;status=:worker_unknown,report,backend)
    index=backend.result.selected
    path=paths[index]
    answer=long_answer(model,question,path)
    report=merge(report,(;answer))
    if answer.status!=:yes && any(i->model.maps[i].preference==:example,path)
        return (;status=:unresolved_matching,report,backend)
    end
    series=isnothing(residual) ? A.residual_series(history,model) : residual
    steps=A.freeze_path(history,model,frame,path;residual=series)
    trace=backend.result.traces[index]
    check_projection(model,question,steps,trace)
    purpose=selected_purpose(question,search,backend,trace)
    guarantee=trace_guarantee(model,question,path,trace,answer,projection)
    if guarantee.status!=:unanimous && any(i->model.maps[i].preference==:example,path)
        return (;status=:unresolved_matching,report=merge(report,(;guarantee)),backend)
    end
    holding=if search.method==:inverse && length(question.targets)>1
        hold_policy(hold_view!(history,model,question;limit),question,trace,path)
    end
    purpose=merge(purpose,(;holding,guarantee))
    bindings=getproperty.(model.rules,:command)
    # Retain input members and the single shared move for all prefixes.
    # History equality and inactive pixels are part of the dependency.
    sources=unique!([e.change.event for e in history.events])
    isempty(history.events) || pushfirst!(sources,first(history.events).change.before)
    append!(sources,question.supported)
    append!(sources,question.negatives)
    append!(sources,get(question,:refined_from,String[]))
    unique!(sources)
    identity=semantic_hash((before,model.sites,bindings,question.color,
        question.targets,getproperty.(model.maps,:move),path,trace))
    rules=[A.motion_record(history,r) for r in model.rules]
    plan=(;id=identity,origin=before,menu=sort(collect(menu)),model.sites,model.members,
        bindings,moves=getproperty.(model.maps,:move),rules,steps,trace,path,projection,
        question,answer,sources,purpose,residual=series,reference=copy(vec(frame)),extent=size(frame))
    if !isempty(get(model,:certified,()))
        plan=merge(plan,(;shared_bindings=model.certified))
    end
    (;status=:offered,report,plan,step=1,id=identity,command=first(steps).command,
        sources,backend,debate,trial=nothing,purpose=:reach)
end

function continue_plan(live,history,model,frame,menu,bindings,invalid,before,worker)
    (;plan,step)=live
    next=plan.steps[step]
    haskey(bindings,next.command) && plan.menu==sort(collect(menu)) || return :menu_changed
    isdisjoint(plan.sources,invalid) && isdisjoint(live.receipts,invalid) || return :withdrawn
    for old in get(plan,:shared_bindings,())
        any(i->plan.bindings[i]==old.command,@view(plan.path[step:end])) || continue
        any(r->r.command==old.command && r.mode==old.mode && r.representative==old.representative &&
            r.button==old.button && issubset(old.sources,r.sources) && issubset(old.aliases,r.aliases),
            get(model,:certified,())) || return :binding_refuted
    end
    reference_present(frame,plan.question) || return :reference_changed
    observed=plan.steps[step-1].values
    for (i,group) in pairs(plan.members)
        all(p->A.pixel(frame,p)==observed[i],group) || return :member_error
    end
    # A newly excluded edge need not invalidate a projected answer. Do
    # not silently replace a frozen map that really lost its witness.
    old_index=Dict(p=>i for (i,p) in pairs(plan.sites))
    new_index=Dict(p=>i for (i,p) in pairs(model.sites))
    for (i,p) in pairs(plan.sites)
        k=get(new_index,p,0)
        k>0 && plan.members[i]==model.members[k] || return :support_changed
    end
    for j in unique(plan.path[step:end])
        index=findfirst(r->r.command==plan.bindings[j],model.rules)
        isnothing(index) && return :condition_changed
        if j==plan.path[step] && !isnothing(model.rules[index].guard)
            A.applicable_motion(history,model.rules[index],frame,menu) || return :condition_changed
        end
        operation=plan.moves[j]
        current=model.maps[index]
        covered=BitSet()
        for b in current.blocks
            targets=BitSet(get(old_index,model.sites[k],0) for k in b.targets)
            for k in b.sources
                old=get(old_index,model.sites[k],0)
                old>0 && operation[old] in targets || return :map_refuted
                push!(covered,old)
            end
        end
        all(i->operation[i]==i || i in covered,eachindex(operation)) || return :support_changed
    end
    # Only the remaining suffix is verified, against its original trace.
    path=plan.path[step:end]
    proof=(;plan.moves,initial=plan.trace[step-1],plan.question.targets,
        bindings=plan.bindings,paths=[path],sizes=role_sizes(plan.question))
    input=(;actions=[next.command],costs=[length(path)],changes=[0],
        predictions=[[nothing]],supported=!isempty(plan.question.supported),proof)
    backend=worker_selection(worker,before,input)
    isnothing(backend.result) && return :worker_unknown
    only(backend.result.traces)==plan.trace[step:end] || return :projection_changed
    sources=unique!([plan.sources;live.receipts])
    (;status=:offered,command=next.command,backend,reports=NamedTuple[],purpose=:continue,
        plan.id,sources,plan,step,trial=nothing,debate=nothing)
end

function propose(book,history,frame,menu,bindings,worker,before,invalid;
                 limit=SLOT_SEARCH_LIMIT,binding_proof=nothing,binding_mode=:observed)
    isempty(history.events) && return (;status=:need_history)
    if !isempty(invalid) && any(e->e.change.event in invalid || e.change.before in invalid,history.events)
        book.live=nothing
        empty!(history.shared_scopes)
        return (;status=:withdrawn)
    end
    binding_mode in (:exact,:representative,:observed,:repeated) || throw(ArgumentError("binding mode"))
    repeated=binding_mode==:repeated
    coordinates=(binding_mode==:observed || repeated) && 6 in menu ? observed_coordinates(history,bindings;repeated) :
        Dict{Command,Command}()
    model=representative_model(history,frame,menu,keys(bindings);invalid,binding_proof,coordinates,
        shared=binding_mode!=:exact,repeated)
    dispatch=bindings
    if any(x->x.mode==:coordinate,model.certified)
        dispatch=copy(bindings)
        for b in model.certified
            b.mode==:coordinate && (dispatch[b.command]=bindings[b.representative])
        end
    end
    result=proposal_from_model(book,history,frame,menu,bindings,worker,before,invalid,model,dispatch,limit)
    isempty(model.certified) && isempty(model.rejected) && return result
    review=(;model.work,accepted=length(model.certified),
        coordinates=count(x->x.mode==:coordinate,model.certified),model.rejected)
    sources=union(get(result,:sources,String[]),[first(history.events).change.before],
        String[e.change.event for e in history.events])
    merge(result,(;sources,binding_review=review))
end

function proposal_from_model(book,history,frame,menu,bindings,worker,before,invalid,model,dispatch,limit)
    interrupted=nothing
    if !isnothing(book.live)
        candidate=continue_plan(book.live,history,model,frame,menu,dispatch,invalid,before,worker)
        candidate isa NamedTuple && return candidate
        interrupted=(;book.live.plan.id,step=book.live.step,reason=candidate)
        book.live=nothing
    end
    reports=NamedTuple[]
    if !isempty(model.rules)
        questions=goals(history,model,frame;book)
        # A bounded failed query is not a negative. Retain its witnesses
        # and let the next observation wake it without expanding all goals.
        remaining=limit
        # An inserted member might have been invisible on the prefix.
        # It cannot simultaneously be the fixed reference for a target.
        shared=isempty(model.certified) ? nothing : Set(Iterators.flatten(model.members))
        eligible=filter(questions) do q
            q.start!=q.targets && isempty(q.negatives) &&
                (isnothing(shared) || all(p->p ∉ shared,
                    (p for c in components(q) for ref in c.refs for p in ref.pixels)))
        end
        supported=filter(q->!isempty(q.supported),eligible)
        trials=filter(q->isempty(q.supported),eligible)
        prepared=NamedTuple[]
        # Compare multiple supported purposes by issued cost before
        # concretizing any one of them. Speculative questions retain
        # separate scopes; their class counts cannot be pooled.
        for q in supported
            remaining>0 || break
            work=project_plan(history,model,frame,menu,q;limit=remaining)
            search=work.search
            remaining-=max(1,search.states)*search.width
            if search.status!="reached"
                push!(reports,(;question=q,work.projection,search,status=:not_reached))
                continue
            end
            preference=get(search,:preference,nothing)
            cost=(search.distance,isnothing(preference) ? search.distance : preference.at)
            push!(prepared,(;question=q,work,cost))
        end
        sort!(prepared;by=x->x.cost)
        for i in 1:length(prepared)+length(trials)
            ready=i<=length(prepared)
            !ready && remaining<=0 && break
            q=ready ? prepared[i].question : trials[i-length(prepared)]
            work=ready ? prepared[i].work : project_plan(history,model,frame,menu,q;limit=remaining)
            ready || (remaining-=max(1,work.search.states)*work.search.width)
            chosen=plan_for_question(history,model,frame,menu,q,before,worker;
                limit=work.search.cap,prepared=work)
            report=merge(chosen.report,(;chosen.status))
            if chosen.status==:unresolved_matching
                report=merge(report,(;chosen.backend))
            end
            push!(reports,report)
            if ready && chosen.status in (:offered,:worker_unknown)
                for pending in @view prepared[i+1:end]
                    push!(reports,(;pending.question,pending.work.projection,
                        search=pending.work.search,status=:deferred))
                end
            end
            chosen.status==:offered && return merge(chosen,(;reports,interrupted))
            chosen.status==:worker_unknown && return merge(chosen,(;reports,interrupted))
        end
    end
    merge(measurement_plan(book,history,frame,bindings,worker,before,reports),(;interrupted,))
end
