# A bounded conditional probability circuit for the fixed public response
# alphabet. This has its own sample space and never licenses the changing
# HMC ensemble or a goal-specific successor distribution.
const EXACT_RESPONSE_VERSION=1
const EXACT_RESPONSE_CURSOR="exact-response/cursor"
const ExactRow=NTuple{6,Int}
const ExactCell=NTuple{5,Int}
const EXACT_ZERO=(0,0,0,0,0,0)
const EXACT_MODEL="public-response/conditional-dirichlet/v1"

function exact_response_version(config,frozen)
    n=get(config.execution,"max_ordinary_actions",nothing)
    return !frozen && n isa Int && n>0 ? EXACT_RESPONSE_VERSION : 0
end

function exact_scope(obs,epoch)
    return semantic_hash([EXACT_MODEL,epoch,obs.game_id,obs.guid,obs.levels_completed,size(last(obs.frames))])
end

function exact_context(obs,action;parts=nothing)
    code=action["id"]
    guard_command(code) && code in obs.available_actions || error("Unbound circuit command")
    previous=guard_command(obs.action["id"]) ? obs.action["id"] : 0
    role=if code==6
        frame=last(obs.frames)
        x,y=action["x"],action["y"]
        checkbounds(Bool,frame,y+1,x+1) || error("Unbound circuit click")
        isnothing(parts) && (parts=color_components(frame))
        i=parts.owner[y+1,x+1]
        cells=parts.groups[i]
        support,contact=frontier_class(parts,i,size(frame)...)
        (;parent=member_root(cells,size(frame,2)),size=length(cells),
            support=length(cells)==1 ? 1 : support,contact)
    end
    return (;code,previous,role)
end

function exact_cells(context)
    (;code,previous,role)=context
    support=isnothing(role) ? 0 : role.support
    contact=isnothing(role) ? 0 : role.contact
    return ((1,0,0,0,0),(2,code,0,0,0),(3,code,previous,support,contact))
end

# Every node is a sum over disjoint indicators. The changed branch is a
# product with a conditional Bernoulli leaf on a click. Missing leaves
# integrate to one; no unobserved click result is counted as a failure.
function exact_leaf(counts::ExactRow,click)
    base=ntuple(i->2counts[i]+1,4)
    click || return base
    split=2*(counts[5]+counts[6]+1)
    return (base[1]*split,base[2]*(2counts[5]+1),base[2]*(2counts[6]+1),base[3]*split,base[4]*split)
end

function exact_reduce(values)
    factor=reduce(gcd,values)
    return map(x->div(x,factor),values)
end

function exact_mix(weights,leaves)
    sums=map(sum,leaves)
    scale=reduce(lcm,BigInt.(sums))
    units=map((w,n)->w*div(scale,n),weights,sums)
    return exact_reduce(ntuple(k->sum(units[i]*leaves[i][k] for i in eachindex(leaves)),length(first(leaves))))
end

function response_marginal(masses)
    length(masses)==4 && return masses
    length(masses)==5 || error("Invalid exact response space")
    return (masses[1],masses[2]+masses[3],masses[4],masses[5])
end

function exact_observed_mass(values,label,overlap)
    if isnothing(overlap)
        return response_marginal(values)[label+1]
    end
    label==1 && length(values)==5 && overlap isa Bool || error("Invalid response branch")
    return values[2+Int(overlap)]
end

function exact_weights(weights,leaves,label,overlap)
    sizes=map(sum,leaves)
    scale=reduce(lcm,BigInt.(sizes))
    return exact_reduce(ntuple(3) do i
        weights[i]*exact_observed_mass(leaves[i],label,overlap)*div(scale,sizes[i])
    end)
end

function new_exact_table(scope)
    return (;scope,version=semantic_hash([scope,0]),weights=(big(1),big(1),big(1)),
        counts=Dict{ExactCell,ExactRow}(),ids=String[],events=String[])
end

function exact_prior(table,keys,click)
    rows=map(k->get(table.counts,k,EXACT_ZERO),keys)
    leaves=map(r->exact_leaf(r,click),rows)
    return (;rows,leaves,masses=exact_mix(table.weights,leaves))
end

function advance_exact_table(table,sample)
    (;label,overlap,keys,id,event)=sample
    prior=exact_prior(table,keys,sample.click)
    weights=exact_weights(table.weights,prior.leaves,label,overlap)
    counts=copy(table.counts)
    for (k,row) in zip(keys,prior.rows)
        counts[k]=ntuple(i->row[i]+(i==label+1 || !isnothing(overlap) && i==5+Int(overlap)),6)
    end
    version=semantic_hash([table.version,id,string.(weights)])
    return (;table.scope,version,weights,counts,ids=[table.ids;id],events=[table.events;event])
end

function exact_basis(index,obs,before)
    cursor=get(index.owners,EXACT_RESPONSE_CURSOR,nothing)
    linked=!isnothing(cursor) && cursor.origin.event==before && obs.action["id"]!=0
    linked && cursor.origin.screens[2]!=exact_screen(obs) && error("Detached response predecessor")
    epoch=linked ? cursor.origin.epoch : before
    scope=exact_scope(obs,epoch)
    if !linked || cursor.origin.table.scope!=scope
        return (;epoch,table=new_exact_table(scope))
    end
    old=cursor.origin.table
    isdisjoint(old.ids,index.invalid) && return (;epoch,table=old)
    # Weights are order dependent. Rebuild only on a withdrawal and use
    # the originally measured, surviving labels, never their predictions.
    table=new_exact_table(scope)
    for id in old.ids
        id in index.invalid && continue
        entry=index.owners[id]
        entry.origin.kind==:exact_response_sample && isdisjoint(entry.reads,index.invalid) ||
            error("Detached response sample")
        table=advance_exact_table(table,entry.origin.sample)
    end
    return (;epoch,table)
end

function exact_prediction(table,obs,before,action;parts=nothing)
    context=exact_context(obs,action;parts)
    prior=exact_prior(table,exact_cells(context),context.code==6)
    return (;model=EXACT_MODEL,table.scope,table.version,before,action=copy(action),context,
        samples=length(table.ids),previous=isempty(table.ids) ? nothing : last(table.events),
        weights=string.(table.weights),prior.rows,masses=string.(prior.masses))
end

function freeze_exact_response(index,obs,before,action;isolated=false,parts=nothing)
    (isolated || !guard_command(action["id"]) || obs.state!="NOT_FINISHED") && return nothing
    table=exact_basis(index,obs,before).table
    prediction=exact_prediction(table,obs,before,action;parts)
    reads=Set([before])
    for id in table.ids
        union!(reads,index.owners[id].reads)
    end
    return (;prediction,reads=sort!(collect(reads)))
end

function exact_observation(before,after,context;parts=nothing)
    frame=last(before.frames)
    label=after.state=="GAME_OVER" ? 3 : after.levels_completed>before.levels_completed ? 2 :
        same_intervention_context(before,after) && all(==(frame),after.frames) ? 0 : 1
    overlap=if label==1 && !isnothing(context.role) && continuous_scene(before,after) &&
            all(f->size(f)==size(frame),after.frames)
        isnothing(parts) && (parts=color_components(frame))
        y,x=divrem(context.role.parent,size(frame,2))
        support=parts.groups[parts.owner[y+1,x+1]]
        length(support)==context.role.size && member_root(support,size(frame,2))==context.role.parent ||
            error("Changed click coverage")
        any(((u,v,c),)->any(f->f[v+1,u+1]!=c,after.frames),support)
    end
    return (;label,overlap)
end

function exact_screen(obs)
    return semantic_hash([obs.game_id,obs.guid,obs.state,obs.levels_completed,obs.win_levels,
        obs.action,obs.available_actions,obs.full_reset,[(size(f),frame_key(f)) for f in obs.frames]])
end

function settle_exact_response!(index,before,after,event,groups,forecast;isolated=false,parts=nothing)
    ref,prior=event["event_id"],event["before_ref"]
    event["completion"]=="confirmed" && ref!=prior && after.action==event["action"] ||
        error("Unbound response circuit receipt")
    group=get(groups,ref,nothing)
    cursor=get(index.owners,EXACT_RESPONSE_CURSOR,nothing)
    root=scoped_event_root(event)
    frozen=semantic_hash(forecast)
    screens=(exact_screen(before),exact_screen(after))
    if !isnothing(cursor)
        old=cursor.origin
        if old.event==ref
            old.frozen==frozen && old.root==root && old.screens==screens && old.group==group && old.isolated==isolated ||
                error("Changed exact response receipt")
            return old.result
        end
        old.sequence<event["sequence"] || error("Out-of-order exact response")
    end
    (;epoch,table)=exact_basis(index,before,prior)
    eligible=!isolated && guard_command(after.action["id"]) && before.state=="NOT_FINISHED"
    eligible==!isnothing(forecast) || error("Missing or unissued exact response")
    if eligible
        forecast==exact_prediction(table,before,prior,after.action;parts) || error("Changed exact response prediction")
    end
    status=!eligible ? "isolated" : isnothing(group) ? "unconfirmed" : group!=ref ? "same_group" :
        !isdisjoint((ref,prior),index.invalid) ? "withdrawn" :
        before.game_id!=after.game_id || before.guid!=after.guid || after.full_reset===true ? "boundary" :
        isempty(table.events) ? "initial" : "scored"
    result=if status in ("initial","scored")
        ref ∉ table.events || error("Duplicate circuit sample")
        (;label,overlap)=exact_observation(before,after,forecast.context;parts)
        keys=exact_cells(forecast.context)
        atom=(;table.scope,event=ref,before=prior,root,keys,click=forecast.context.code==6,label,overlap)
        id="exact-response/"*semantic_hash(atom)
        sample=merge(atom,(;id))
        id ∉ index.invalid || error("Retired observation")
        register_consumer!(index,id,(;kind=:exact_response_sample,sample);reads=[prior,ref])
        table=advance_exact_table(table,sample)
        (;status,group,source=frozen,label,overlap,id,version=table.version,weights=string.(table.weights))
    else
        (;status,group,source=frozen,version=table.version,weights=string.(table.weights))
    end
    origin=(;kind=:exact_response_cursor,epoch,event=ref,root,screens,group,isolated,frozen,sequence=event["sequence"],table,result)
    register_consumer!(index,EXACT_RESPONSE_CURSOR,origin)
    return result
end

function check_exact_permissions(index,obs,before,action,record)
    version=get(record,"exact_response_version",0)
    if version===0
        haskey(record,"exact_response") && error("Unversioned exact response")
        return nothing
    end
    version===EXACT_RESPONSE_VERSION && !isnothing(obs) && get(record,"unclaimed_version",0)>=9 ||
        error("Invalid response prediction authority")
    contract=freeze_exact_response(index,obs,before,action;isolated=haskey(record,"isolated_probe"))
    expected=isnothing(contract) ? nothing : contract.prediction
    haskey(record,"exact_response")==!isnothing(expected) &&
        semantic_hash(get(record,"exact_response",nothing))==semantic_hash(expected) ||
        error("Detached response prediction")
    return expected
end

function verify_exact_record!(history,before,after,event,decision,recorded)
    expected=check_exact_permissions(history.index,before,event["before_ref"],event["action"],decision)
    actual=settle_exact_response!(history.index,before,after,event,history.groups,expected;
        isolated=haskey(decision,"isolated_probe"))
    semantic_hash(actual)==semantic_hash(recorded["exact_response"]) || error("Changed response prediction settlement")
    return nothing
end
