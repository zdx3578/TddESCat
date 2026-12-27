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
    for rule in rules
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
    postings=Dict{Int,Vector{Address}}()
    for i in CartesianIndices(frame)
        push!(get!(Vector{Address},postings,Int(frame[i])),(i[2]-1,i[1]-1))
    end
    for profile in profiles
        (;rule,prior,values,witness,value)=profile
        required=[((0,0),prior)]
        for (axis,v) in zip(rule.axes,values)
            # Only a literal colour can index the raw posting. Mapped
            # axes are tested on the actual site after this restriction.
            length(axis.program)==3 && !isnothing(v) && axis.program[1:2]==(:relative_cell,:click) &&
                push!(required,(axis.program[3],v))
        end
        offset,reading=argmin(pair->length(get(postings,pair[2],())),required)
        for site in get(postings,reading,())
            x,y=site .- offset
            command=(6,x,y)
            checkbounds(Bool,frame,y+1,x+1) && frame[y+1,x+1]==prior &&
                !haskey(attempts,command) && (isnothing(permitted) || command in permitted) || continue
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


# Prefer a tested, observable reversal. A target supported only by a
# conjecture is an experiment, not a demonstration of exclusive causation.
function quotient_control(memory,forecasts,commands,original,owners)
    (original==1 && length(commands)>1 && !isnothing(memory.previous)) || return nothing
    reverse_goal=Set{Edit}((column,row,observed,prior)
        for (column,row,prior,observed) in memory.previous.endpoint)
    baseline=first(forecasts)
    rival=get(baseline,:quotient,nothing)
    ranked=Tuple{NTuple{5,Int},Int,Vector{Edit}}[]
    for (index,forecast) in pairs(forecasts)
        proof=get(forecast,:quotient,nothing)
        (isnothing(proof) || isempty(proof.eligible)) && continue
        targets=Edit[edit for edit in proof.eligible if length(owners[(0,edit...)])==1]
        isempty(targets) && continue
        restores=filter(in(reverse_goal),targets)
        goal=isempty(restores) ? targets : restores
        # A contrast has to contradict EVERY actually retained target.
        opposed=index!=1 && all(goal) do edit
            baseline.expects_empty || (!isnothing(rival) &&
                (rival.enabled || edit[1:2] in rival.held)) ||
                any(row->row[1]==0 && row[2:3]==edit[1:2] && row[5]!=edit[4],baseline.edits)
        end
        # When tests have equal control priority, vary a single confirmed
        # read at the smallest positive distance from the preceding click.
        tested=any(entry->entry.target in goal,get(proof,:distinctions,()))
        distance=tested && memory.previous.command[1]==6 ?
            click_distance(commands[index],memory.previous.command) : 0
        score=(Int(!isempty(restores)),Int(opposed),Int(distance>0),-distance,Int(index==1))
        push!(ranked,(score,index,goal))
    end
    isempty(ranked) && return nothing
    score,index,targets=ranked[argmax(first.(ranked))]
    index==1 && return nothing
    reason=score[2]==1 ? :quotient_contrast : :quotient_experiment
    prior=argmax([(item[1][1],item[1][2],item[1][5]) for item in ranked])
    (;index,reason,without_distinction=commands[ranked[prior][2]],targets=[(0,edit...) for edit in targets])
end

# Materialise only the program instances admitted by the composition.
# A two-dimensional map key is a value, not a JSON object property.
function read_program_image(program)
    map(program) do v
        v isa AbstractDict ? [(k,v[k]) for k in sort!(collect(keys(v)))] : v
    end
end

function paid_quotient_bindings(memory,forecast)
    q=get(forecast,:quotient,nothing)
    groups=NamedTuple[]
    (isnothing(q) || (!q.enabled && isempty(q.applied))) && return groups
    report=memory.quotient.predictions[forecast.command]
    report.admitted || !q.enabled || error("Unconfirmed endpoint read")
    function programs(items)
        definitions=NamedTuple[]
        for (identity,sources) in items
            scope,reference,axes,values,answer=identity
            push!(definitions,(;scope,reference,axes=map(read_program_image,axes),values,answer,sources))
        end
        isempty(definitions) && error("Unwitnessed quotient use")
        allunique(definitions) || error("Repeated quotient reader")
        definitions
    end
    if q.enabled
        active=programs((x.identity,x.rule.dependencies) for x in report.confirmed)
        push!(groups,(;kind="endpoint",port=nothing,targets=report.edits,active))
    end
    for i in q.applied
        m=report.members[i]
        m.value>=0 || error("Conflicting member use")
        active=programs((x.reading,x.sources) for x in m.candidates if x.verified)
        targets=Edit[(site...,m.observed,m.value) for site in m.sites]
        push!(groups,(;kind="member",port=m.scope,targets,active))
    end
    groups
end
