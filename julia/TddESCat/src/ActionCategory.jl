# The free category on occurrences of public interventions. Its objects are
# positions in the confirmed trace. Matching pixels never identify two
# positions. The ordered paths below are views of RelationAgenda, not a
# second store of observations.
action_identity(at)=(;source=at,target=at,edges=Tuple[])
function action_generator(row)
    row.before!=row.event && first(row.command) in 1:6 ||
        throw(ArgumentError("Not a continuous public action"))
    return (;source=row.before,target=row.event,edges=Tuple[(row.event,row.command,row.detail)])
end

function compose_actions(left,right)
    left.target==right.source || throw(ArgumentError("Unpaid gap in public path"))
    return (;source=left.source,target=right.target,edges=[left.edges;right.edges])
end

function action_path(rows)
    path=action_identity(first(rows).before)
    for row in rows
        path=compose_actions(path,action_generator(row))
    end
    allunique([path.source;first.(path.edges)]) || throw(ArgumentError("Repeated public receipt"))
    return path
end

# A pair of consecutive arrows is the smallest test of how one readout
# behaves in a right context. Prediction holds out the live response.
function action_contexts(rows,command,at,cutoff)
    input=rows[at].summary
    return [i for i in 1:cutoff if rows[i].summary==input && rows[i+1].command==command &&
        rows[i].event==rows[i+1].before]
end

function action_partition(rows;max_work=20000)
    path=action_path(rows)
    n=length(rows)
    r=last(rows)
    view=(;r.summary,r.detail,start=path.source,length=n,path=semantic_hash(path))
    n==1 && return (;view...,status=:initial)
    leads=action_contexts(rows,r.command,n-1,n-1)
    input=rows[n-1].summary
    events=[rows[i+1].event for i in leads]
    answers=[rows[i+1].detail for i in leads]
    partition=(;view...,input,events)
    if allequal(answers)
        columns=NamedTuple[]
        key=()
        status=length(leads)==1 ? :new_input : :repeated
    else
        # Use the same bounded left and right closures, section solver and
        # branch checker as the next dispatch, even on unrequested answers.
        revision=context_revision(rows,r.command;max_work)
        if revision.status!=:refined
            # A collision of the available columns can predate this action. The latest
            # example may itself be distinguishable from both endpoints.
            width=min(3,first(leads)-1)
            spatial=all(r->hasproperty(r,:spatial),rows)
            same(i,j)=all(k->rows[i-k].command==rows[j-k].command &&
                rows[i-k].detail==rows[j-k].detail &&
                (!spatial || rows[i-k].spatial==rows[j-k].spatial),0:width)
            pair=first((i,j) for i in eachindex(answers) for j in i+1:length(leads)
                if answers[i]!=answers[j] && (revision.status!=:insufficient_reads || same(leads[i],leads[j])))
            return (;partition...,revision.status,conflict=[events[first(pair)],events[last(pair)]])
        end
        columns=revision.material.selected
        key=last(revision.material.cases).key
        status=:refined
    end
    # Occurrence identifiers are proof pointers only. Class membership is
    # a readout equivalence, never a claim of object identity or control.
    class_id=semantic_hash((input,r.command,columns,key,r.detail))
    return (;partition...,status,columns,key,class_id)
end

function action_category(agenda,unit)
    source=unit.source
    rows=unit.boundary=="continuous" && source.action["id"] in 1:6 ?
        context_prefix(agenda,source.event) : NamedTuple[]
    return classify_intervention(rows,source,unit.initial.unit,unit.boundary,length(unit.phases))
end

function classify_intervention(rows,source,unit,boundary,phases;extended=true)
    command=action_key(source.action)
    base=(;version=extended ? 2 : 1,unit,source=source.before,target=source.event,command,boundary,phases)
    first(command)==7 && return (;base...,status=:isolated)
    boundary=="continuous" || return (;base...,status=:boundary)
    isempty(rows) && return (;base...,status=:unreadable)
    r=last(rows)
    r.before==source.before && r.command==command || error("Category lost the paid intervention")
    result=action_partition(rows)
    if !extended && result.status==:insufficient_reads
        result=merge(result,(;status=:fixed_conflict))
    end
    return (;base...,result...)
end
