# Read the full public response independently of object correspondence. The
# row key includes a concrete command, including both coordinates of a click.
# These observations cannot by themselves confer control or causation.
const RECEIPT_DIMENSIONS_VERSION=1
const RESPONSE_READERS=(
    state=("game-state",:final),progress=("level",:final),
    enabled=("command-set",:final),disabled=("command-set",:final),
    final_changes=("pixel",:final),onset=("response-phase",:indexed),
    last_edit=("response-phase",:indexed),returned=("boolean",:final),
    phases=("response-phase",:final),phase_changes=("pixel-sequence",:indexed))
const RESPONSE_SIGNATURES=map(keys(RESPONSE_READERS)) do k
    unit,phase=getproperty(RESPONSE_READERS,k)
    dimension_material(DimensionDefinition(k,:response,unit;clock=:response,frame=:screen,
        phase,program=(op="public_receipt",field=String(k)),uses=(:predict,:verify,:experiment)))
end
const RESPONSE_SCHEMA=semantic_hash(RESPONSE_SIGNATURES)

function receipt_dimension_row(pattern;endpoint_view=nothing)
    before,after=pattern.public_before,pattern.public_after
    isnothing(before) && error("Receipt has no predecessor")
    counts=receipt_window_counts(pattern;endpoint_view)
    comparable=pattern.boundary in (:continuous,:level_boundary)
    visible=all(!isnothing,counts.changes)
    intervals=visible ? findall(>(0),counts.changes) : Int[]
    # -1 denotes a measured absence of edits, not a missing frame.
    onset=visible ? (isempty(intervals) ? -1 : first(intervals)-1) : nothing
    last_edit=visible ? (isempty(intervals) ? -1 : last(intervals)-1) : nothing
    returned=visible && !isnothing(counts.final_changes) ? !isempty(intervals) && counts.final_changes==0 : nothing
    enabled=comparable ? sort!(setdiff(collect(after.available_actions),collect(before.available_actions))) : nothing
    disabled=comparable ? sort!(setdiff(collect(before.available_actions),collect(after.available_actions))) : nothing
    row=(;state=after.state,progress=comparable ? after.levels_completed-before.levels_completed : nothing,
        enabled,disabled,counts.final_changes,onset,last_edit,returned,phases=length(counts.changes),
        phase_changes=visible ? counts.changes : nothing)
    keys(row)==keys(RESPONSE_READERS) || error("Receipt readers changed without a schema revision")
    return row
end

# Use only the visits of this exact pre-state and command. Keep whole rows,
# including counterexamples. Merging identical readings preserves their
# multiplicity without manufacturing combinations of disjoint observations.
function freeze_receipt_dimensions(agenda,before,context,action)
    command=action_key(action)
    rows=NamedTuple[]
    positions=Dict{String,Int}()
    previous=agenda.previous
    if 1<=command[1]<=6 && previous>0 && relation_ref(agenda.samples[previous])==before
        first_live=previous-agenda.samples[previous].history_depth+1
        for i in Iterators.reverse(get(agenda.visits,(context,command),Int[]))
            i<first_live && break
            r=agenda.samples[i]
            pat=r.effects.pattern
            isnothing(pat) && continue
            r.context==context && action_key(r.effects.action)==command && pat.event==relation_ref(r) &&
                pat.before==r.effects.before_id || error("Invalid receipt scope")
            values=receipt_dimension_row(pat)
            key=canonical_bytes(values)
            index=get(positions,key,0)
            if index==0
                push!(rows,(;values,source=pat.event,prior=pat.before,multiplicity=1))
                positions[key]=length(rows)
            else
                rows[index]=merge(rows[index],(multiplicity=rows[index].multiplicity+1,))
            end
        end
    end
    return (;version=RECEIPT_DIMENSIONS_VERSION,schema=RESPONSE_SCHEMA,before,context,command,rows)
end

function settle_receipt_dimensions(contract,pattern,action;endpoint_view=nothing)
    contract.before==pattern.before && contract.command==action_key(action) &&
        contract.schema==RESPONSE_SCHEMA && contract.version==RECEIPT_DIMENSIONS_VERSION ||
        error("Frozen receipt contract changed")
    actual=receipt_dimension_row(pattern;endpoint_view)
    # Preserve the identity of each compatible branch even if each column
    # happens to be supported somewhere in the historical population.
    compatible=Int[]
    complete=Int[]
    for (i,row) in pairs(contract.rows)
        known=true
        matched=true
        for k in keys(actual)
            v,w=getproperty(actual,k),getproperty(row.values,k)
            if isnothing(v) || isnothing(w)
                known=false
            elseif !isequal(v,w)
                matched=false
                break
            end
        end
        matched && push!(compatible,i)
        matched && known && push!(complete,i)
    end
    verdicts=map(keys(actual)) do field
        now=getproperty(actual,field)
        known=[getproperty(r.values,field) for r in contract.rows]
        isempty(known) ? "no_source" : isnothing(now) ? "unread" :
            now in known ? "observed" : nothing in known ? "open" : "counterexample"
    end
    joint=isempty(contract.rows) ? "no_source" : !isempty(complete) ? "observed" :
        isempty(compatible) ? "counterexample" : "open"
    return (;pattern.event,actual,checks=NamedTuple{keys(actual)}(verdicts),compatible,complete,joint)
end
