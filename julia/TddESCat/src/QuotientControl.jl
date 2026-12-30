# The same issued prefix is shared by selection, the final forecast and
# subsequent settlement. Never issue an edit into an explicitly held site.
function integrate_quotient!(memory,frame,command,output,reads,unchanged,contested,recurrent,hold)
    report=quotient_forecast(memory,frame,command)
    isnothing(report) && return nothing
    union!(reads,report.reads)
    visible=Set{Edit}(Base.tail(edit) for edit in output if first(edit)==0)
    extra=Edit[]
    enabled=report.admitted && issubset(visible,report.edits) &&
            (!hold || isempty(report.edits)) && (!recurrent || length(visible)==length(report.edits))
    if enabled
        for edit in report.edits
            edit in visible && continue
            column,row=edit[1],edit[2]
            if (column,row) in contested || unchanged[row+1,column+1]
                enabled=false
                empty!(extra)
                break
            end
            push!(extra,edit)
        end
    end
    candidate_count=length(report.candidates)
    command_read=enabled && all(report.confirmed) do item
        item.rule.reference===:click || any(axis->axis.program[1] in
            (:current_kind,:click,:displacement,:from_effect),item.rule.axes)
    end
    # An autonomous clock is not evidence for choosing a button.
    series=get(memory.fibers,TemporalKey,nothing)
    eligible=command_read ? Edit[edit for edit in report.edits if
        isnothing(series) || !time_explains(series.sequence,(0,edit...))] : Edit[]
    allocation=integrate_members!(report,visible,extra,eligible,unchanged,contested,series,enabled || recurrent || hold)
    append!(output,((0,edit...) for edit in allocation.extra))
    usage=copy(allocation.invented)
    if enabled && any(item->any(is_invented_read,item.rule.axes),report.confirmed)
        sort!(union!(usage,report.edits))
    end
    distinctions=NamedTuple[]
    for item in report.members
        isempty(item.distinctions) && continue
        target=(only(item.sites)...,item.observed,item.value)
        target in allocation.eligible || continue
        push!(distinctions,(;target,first(item.distinctions)...))
    end
    (;enabled,allocation.extra,allocation.eligible,allocation.held,allocation.applied,invented=usage,distinctions,candidate_count,report.conflict,
      confirmed=length(report.confirmed),versions=memory.quotient.worker.versions)
end

click_distance(command,anchor)=abs(command[2]-anchor[2])+abs(command[3]-anchor[3])

# A proposal grants no right to a goal which the downstream generator
# retracts. Evaluate only the winning quotient candidate on this prefix.
function prepare_quotient(memory,frame,menu,command,equalize)
    common=common_forecast(memory.history,frame,command,menu)
    generated=generated_forecast(memory.generated,memory,frame,command,common;equalize)
    (;command,common,generated)
end

function verify_quotient_goal(prepared,targets)
    edits=Set(prepared.generated.prediction.edits)
    !isempty(targets) && all(in(edits),targets)
end

# A definition names one finite map and its immediate input. A request
# never enumerates the colour product, or interprets a quotient as a pixel.
# Profiles share only the geometric query. Trial and witness checks stay
# with their supplier, including when two maps induce identical partitions.
function quotient_click_images(worker::ActionKernel,frame,profiles,attempts,permitted)
    height,width=size(frame)
    height>0 && width>0 && !isempty(profiles) || throw(ArgumentError("missing click image"))
    columns=Tuple{Int,Vector{Tuple{Int,Int}}}[]
    ids=Dict{eltype(columns),Int}()
    patterns=Vector{NTuple{4,Int}}[]
    index=Dict{eltype(patterns),Int}()
    binding=Int[]
    for p in profiles
        pattern=NTuple{4,Int}[(0,0,p.prior,0)]
        for (axis,value) in zip(p.rule.axes,p.values)
            program=axis.program
            program[1:2]==(:relative_cell,:click) || continue
            column=0
            for k in 4:length(program)
                rows=sort!(Tuple{Int,Int}[(a,b) for (a,b) in program[k]])
                node=(column,rows)
                column=get!(ids,node) do
                    push!(columns,node)
                    length(columns)
                end
            end
            push!(pattern,(program[3]...,value,column))
        end
        unique!(pattern)
        push!(binding,get!(index,pattern) do
            push!(patterns,pattern)
            length(patterns)
        end)
    end
    included=!isnothing(permitted)
    domain=Int[]
    for cmd in (included ? permitted : keys(attempts))
        cmd[1]==6 || continue
        x,y=cmd[2],cmd[3]
        checkbounds(Bool,frame,y+1,x+1) && !(included && haskey(attempts,cmd)) || continue
        push!(domain,1+x+y*width)
    end
    sort!(unique!(domain))
    request=IOBuffer()
    println(request,length(patterns))
    println(request,-height,' ',width)
    println(request,join((Int(v) for v in transpose(frame)),' '))
    println(request,length(columns),' ',Int(included),' ',length(domain))
    isempty(domain) || println(request,join(domain,' '))
    for (parent,rows) in columns
        println(request,parent)
        send_role_group(request,rows)
    end
    for pattern in patterns
        send_role_group(request,pattern)
    end
    reply=action_exchange(worker,request,"rebind")
    at=1
    matches=NamedTuple[]
    for pattern in patterns
        at+3<=length(reply) || error("truncated projected binding")
        anchor,seeds,checked,n=reply[at:at+3]
        arity=length(unique(r[1:2] for r in pattern))
        1<=anchor<=arity && 0<=n<=seeds<=length(frame) && 0<=checked<=seeds*(arity-1) ||
            error("invalid projected binding")
        origins=read_points(reply,at+4,n)
        at+=4+2n
        push!(matches,(;origins,anchor,seeds,checked))
    end
    at==length(reply)+1 || error("trailing projected bindings")
    (;matches,binding,columns=length(columns))
end

# Invert observed click reads by intersecting their visible postings.
# A previous movement may supply the context. The nominal command here
# determines the scope only; it is never sent or used as an observation.
function quotient_click_candidates(memory,frame,attempts;permitted=nothing)
    learning,previous=memory.quotient,memory.previous
    result=NamedTuple[]
    (isnothing(learning) || isnothing(previous)) && return result
    basis=quotient_input(previous,frame,(6,-1,-1))
    scope=(quotient_scope(basis),:point,-1,-1)
    rules=get(learning.members.rules,scope,nothing)
    isnothing(rules) && return result
    records=learning.members.samples[scope]
    profiles=NamedTuple[]
    for rule in confirmed_point_rules(rules,scope,learning.trials)
        any(axis->axis.program[1:2]==(:relative_cell,:click),rule.axes) || continue
        seen=Set{Tuple{Int,Int}}()
        for (index,group) in pairs(rule.proof.classes)
            # The common point role intentionally erases the old colour
            # from its output. Recover the binding from the public input.
            prior=quotient_read(records[index].input,(:relative_cell,:click,(0,0)))
            (group,prior) in seen && continue
            push!(seen,(group,prior))
            answer=rule.answers[rule.proof.table[group]]
            value=only(answer)[4]
            (index in rule.unresolved || value==prior || !(0<=value<256)) && continue
            values=Tuple(axis.values[index] for axis in rule.axes)
            any(isnothing,values) && continue
            identity=quotient_identity(scope[1],rule,values,answer)
            successes,failures=get(learning.trials,(scope,prior,identity),(0,0))
            successes>0 && failures==0 || continue
            binding=(;representative=index,support=count(==(group),rule.proof.classes))
            binding.support>=2 || continue
            witness=click_distinction(rule,binding,records,prior,value)
            isnothing(witness) && continue
            push!(profiles,(;rule,prior,values,witness,value,binding))
        end
    end
    isempty(profiles) && return result
    images=quotient_click_images(learning.worker,frame,profiles,attempts,permitted)
    for (profile,slot) in zip(profiles,images.binding)
        (;rule,prior,values,witness,value)=profile
        for (x,y) in images.matches[slot].origins
            command=(6,x,y)
            checkbounds(Bool,frame,y+1,x+1) && frame[y+1,x+1]==prior &&
                !haskey(attempts,command) && (isnothing(permitted) || command in permitted) ||
                error("projected binding escaped the permitted image")
            input=QuotientInput(command,basis.previous,basis.center,basis.count,basis.windows,frame)
            all(quotient_read(input,axis.program)==v for (axis,v) in zip(rule.axes,values)) || continue
            if any(axis->length(axis.program)>3 && axis.program[1:2]==(:relative_cell,:click),rule.axes)
                witness=click_distinction(rule,profile.binding,records,prior,value;input)
                isnothing(witness) && continue
            end
            push!(result,(;command,prior,value,witness,reads=rule.dependencies))
        end
    end
    anchor=previous.command[1]==6 ? previous.command : (6,basis.center...)
    sort!(result;by=r->(click_distance(r.command,anchor),r.command[3],r.command[2]))
end


# Send the observed relation, without suppressing a candidate, choosing
# a reversal or deciding which contrast is conclusive on the host.
function adjacent_decision(worker,previous,forecasts,observations)
    n=length(forecasts)
    baseline=first(forecasts)
    rival=get(baseline,:quotient,nothing)
    held=isnothing(rival) ? Address[] : rival.held
    prior=isnothing(previous) ? Edit[] : previous.endpoint
    anchor=isnothing(previous) ? (0,-1,-1) : previous.command
    images=Edit[]
    ids=Dict{Edit,Int}()
    image(edit)=get!(ids,edit) do
        push!(images,edit)
        length(images)
    end
    links=[(image(edit),command...) for (command,edit) in observations]
    body=IOBuffer()
    for row in forecasts
        proof=get(row,:quotient,nothing)
        claims=Int[image(Base.tail(edit)) for edit in row.edits if first(edit)==0]
        confirmed=Int[image(Base.tail(edit)) for edit in row.confirmed]
        candidates=isnothing(proof) ? Int[] : Int[image(edit) for edit in proof.eligible]
        tested=isnothing(proof) ? Int[] : Int[image(item.target) for item in proof.distinctions]
        groups=(claims,confirmed,candidates,tested)
        println(body,join((row.command...,row.conflicts,length.(groups)...),' '))
        for group in groups
            println(body,join(group,' '))
        end
    end
    request=IOBuffer()
    menu=unique([row.command[1] for row in forecasts])
    println(request,length(menu))
    println(request,join((-6,length(images),length(links),length(prior),length(held),
        Int(baseline.expects_empty),Int(!isnothing(rival) && rival.enabled)),' '))
    println(request,join(menu,' '))
    println(request,n)
    println(request,join(anchor,' '))
    for item in images
        println(request,join(item,' '))
    end
    for link in links
        println(request,join(link,' '))
    end
    write(request,take!(body))
    for item in prior
        println(request,join(item,' '))
    end
    for site in held
        println(request,join(site,' '))
    end
    reply=action_exchange(worker,request,"public_domain")
    length(reply)>=3+3n || error("Truncated adjacent decision")
    chosen,mode,prior_choice=reply[1:3]
    1<=chosen<=n && mode in 0:2 || error("Unbound adjacent decision")
    scores=NTuple{3,Int}[]
    for (i,row) in pairs(forecasts)
        score=(reply[3i+1],reply[3i+2],reply[3i+3])
        0<=score[1]<=score[2]==row.proven && score[3]==-row.conflicts ||
            error("Unbound adjacent support")
        push!(scores,score)
    end
    retained=reply[4+3n:end]
    allunique(retained) && all(k->checkbounds(Bool,images,k),retained) || error("Unbound effect image")
    targets=NTuple{5,Int}[(0,images[k]...) for k in retained]
    selected=forecasts[chosen]
    if mode==0
        prior_choice==0 && length(targets)==scores[chosen][1] && issubset(targets,selected.confirmed) ||
            error("Unbound confirmed target")
        return (;chosen,scores,target=targets,promotion=nothing)
    end
    chosen!=1 && 1<=prior_choice<=n && !isempty(targets) && all(t->first(t)==0,scores) &&
        issubset(images[retained],selected.quotient.eligible) || error("Unbound contrast")
    promotion=(;index=chosen,reason=mode==2 ? :quotient_contrast : :quotient_experiment,
        without_distinction=forecasts[prior_choice].command,targets)
    # If the complete composition later refuses this promotion, the
    # original command is still the only incumbent.
    (;chosen=1,scores,target=NTuple{5,Int}[],promotion)
end

# Materialise only the program instances admitted by the composition.
# A two-dimensional map key is a value, not a JSON object property.
function read_program_image(program)
    map(program) do v
        v isa AbstractDict ? [(k,v[k]) for k in sort!(collect(keys(v)))] : v
    end
end

# Freeze only the diagrams actually read by the chosen command. Several
# definitions may share a numerical factor or a complete projection graph.
# Neither their reader names nor their admission is shared by that fact.
function paid_quotient_family(axis)
    isempty(axis.steps) && return (;nodes=[[read_program_image(axis.program)]],arrows=Tuple[])
    ids=Dict{Vector{Int},Int}()
    nodes=Vector{Tuple}[]
    arrows=Tuple[]
    function node(column,names)
        id=get!(ids,column) do
            push!(nodes,names)
            length(nodes)
        end
        nodes[id]==names || error("Inconsistent quotient aliases")
        id
    end
    for step in axis.steps
        source=node(step.parent,step.from)
        target=node(step.child,step.to)
        source!=target && step.table[step.parent]==step.child &&
            maximum(step.child)<maximum(step.parent) || error("Unpaid quotient projection")
        push!(arrows,(source,target,step.table))
    end
    sink=ids[axis.column]
    last(arrows)[2]==sink && axis.program in nodes[sink] || error("Unbound quotient alias")
    (;nodes=[map(read_program_image,row) for row in nodes],arrows)
end

function paid_quotient_group(kind,port,targets,items,samples)
    active=NamedTuple[]
    paths=NamedTuple[]
    factors=NamedTuple[]
    templates=NamedTuple[]
    readers=Tuple[]
    path_ids=IdDict{Vector{QuotientProjection},Int}()
    roots=Dict{Tuple,Int}()
    factor_ids=Dict{Tuple,Int}()
    schemes=Dict{Tuple,Int}()
    names=Dict{Tuple,Int}()
    graphs=Dict{NamedTuple,Int}()
    function read_id(axis,value)
        # Equal terminal programs from distinct references can have
        # different intermediate maps. Share only an identical graph.
        steps=axis.steps
        # Empty edge lists do not encode a root, even if the same list
        # object is reused when instantiating several readers.
        id=if isempty(steps)
            get!(roots,axis.program) do
                push!(paths,paid_quotient_family(axis))
                length(paths)
            end
        else
            get!(path_ids,steps) do
                graph=paid_quotient_family(axis)
                get!(graphs,graph) do
                    push!(paths,graph)
                    length(paths)
                end
            end
        end
        get!(names,(id,axis.program,value)) do
            alias=isempty(steps) ? 1 : findfirst(==(axis.program),last(steps).to)
            isnothing(alias) && error("Missing terminal reader")
            push!(readers,(id,alias,value))
            length(readers)
        end
    end
    rows=isnothing(samples) ? nothing : [(x.before,x.event) for x in samples]
    evidence=isnothing(rows) ? String[] : sort!(unique!(String[x for pair in rows for x in pair]))
    verified=Base.IdSet{Vector{String}}()
    for (identity,sources,rule) in items
        scope,reference,axes,values,answer=identity
        if isnothing(samples)
            push!(active,(;scope,reference,axes=map(read_program_image,axes),values,answer,sources))
            continue
        end
        in!(sources,verified) || sources==evidence || error("Changed quotient rows")
        rule.dependencies==sources && rule.reference==reference &&
            Tuple(a.program for a in rule.axes)==axes && length(axes)==length(values) &&
            length(rule.proof.classes)==length(samples) || error("Stale quotient application")
        proof=rule.proof
        factor=get!(factor_ids,(proof.classes,proof.table,rule.unresolved)) do
            push!(factors,(;proof.classes,proof.table,unresolved=collect(rule.unresolved)))
            length(factors)
        end
        template=get!(schemes,(scope,reference,answer)) do
            push!(templates,(;scope,reference,answer))
            length(templates)
        end
        inputs=Int[read_id(axis,value) for (axis,value) in zip(rule.axes,values)]
        push!(active,(;template,inputs,factor))
    end
    isempty(active) && error("Unwitnessed quotient use")
    allunique(active) || error("Repeated quotient reader")
    group=(;kind,port,targets,active)
    isnothing(samples) && return group
    merge(group,(;diagram=(;rows,paths,readers,templates,factors)))
end

function paid_quotient_bindings(memory,forecast;diagrams=false)
    q=get(forecast,:quotient,nothing)
    groups=NamedTuple[]
    (isnothing(q) || (!q.enabled && isempty(q.applied))) && return groups
    report=memory.quotient.predictions[forecast.command]
    report.admitted || !q.enabled || error("Unconfirmed endpoint read")
    if q.enabled
        samples=diagrams ? memory.quotient.samples[first(first(report.confirmed).identity)] : nothing
        items=((x.identity,x.rule.dependencies,x.rule) for x in report.confirmed)
        push!(groups,paid_quotient_group("endpoint",nothing,report.edits,items,samples))
    end
    for i in q.applied
        m=report.members[i]
        m.value>=0 || error("Conflicting member use")
        samples=diagrams ? memory.quotient.members.samples[m.scope] : nothing
        items=((x.reading,x.sources,diagrams ? x.rule : nothing)
               for x in member_witnesses(m.candidates))
        targets=Edit[(site...,m.observed,m.value) for site in m.sites]
        push!(groups,paid_quotient_group("member",m.scope,targets,items,samples))
    end
    groups
end
