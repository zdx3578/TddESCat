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
    (;enabled,allocation.extra,allocation.eligible,allocation.held,invented=usage,candidate_count,report.conflict,
      confirmed=length(report.confirmed),versions=memory.quotient.worker.versions)
end

# Prefer a tested, observable reversal. A target supported only by a
# conjecture is an experiment, not a demonstration of exclusive causation.
function quotient_control(memory,forecasts,commands,original,owners)
    (original==1 && length(commands)>1 && !isnothing(memory.previous)) || return nothing
    reverse_goal=Set{Edit}((column,row,observed,prior)
        for (column,row,prior,observed) in memory.previous.endpoint)
    baseline=first(forecasts)
    rival=get(baseline,:quotient,nothing)
    ranked=Tuple{NTuple{3,Int},Int,Vector{Edit}}[]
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
        score=(Int(!isempty(restores)),Int(opposed),Int(index==1))
        push!(ranked,(score,index,goal))
    end
    isempty(ranked) && return nothing
    score,index,targets=ranked[argmax(first.(ranked))]
    index==1 && return nothing
    reason=score[2]==1 ? :quotient_contrast : :quotient_experiment
    (;index,reason,targets=[(0,edit...) for edit in targets])
end
