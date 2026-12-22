# A confirmed dispatch consumes the special priority of the first encounter.
# Its control authority, return payment and underlying observation stay intact.
function motion_priority_read(index,reader,target,payment,excluded)
    grant=active_control_grant(index,target)
    !isnothing(grant) && payment.grant==grant.id && motion_return_read(index,grant)==payment ||
        error("Unpaid priority reader")
    scope=control_service_scope(reader,target)
    owner=get(index.owners,scoped_claim_key(scope),nothing)
    live=NamedTuple[]
    issued=NamedTuple[]
    if !isnothing(owner)
        for id in owner.origin.facts
            fact=index.owners[id].origin.fact
            fact.id==id && fact.reader==fact.question==reader && fact.scope==scope && fact.purpose=="control" ||
                error("Unrelated service inside a metered priority")
            retained=id ∉ index.invalid
            retained && push!(live,fact)
            push!(issued,(;id,fact.event,fact.sequence,retained))
        end
        sort!(issued;by=f->(f.sequence,f.id))
        isempty(issued) && error("Empty motion service owner")
    end
    status=isempty(issued) ? :fresh : reduce_scoped_facts(live).status
    withheld=false
    if !isnothing(excluded) && status==:supported && length(issued)==length(live)==1
        fact=only(live)
        if fact.sequence==excluded
            source=scoped_receipt(index,fact.event)
            applied=isnothing(source) ? nothing : get(source.result,:motion_application,nothing)
            # A co-service or an arbitrary service of the same action cannot be
            # substituted. Only hide this successful application's priority read.
            withheld=!isnothing(applied) && applied.control==fact.id && applied.control_eligible &&
                applied.control_outcome==:supported && applied.question==reader && applied.scope==target &&
                applied.grant==grant.id && applied.request==payment.request && applied.resolution==payment.resolution &&
                applied.event==fact.event && source.sequence==fact.sequence
        end
    end
    return (;reader,target,scope,payment,issued,status,withheld,first=isempty(issued) || withheld)
end

function first_metered_encounter(index,p,priorities)
    key=(p.question,p.control_use.scope)
    row=isnothing(priorities) ? nothing : get(priorities,key,nothing)
    return isnothing(row) ? isnothing(current_scoped_claim(index,control_service_scope(key...))) : row.first
end

function check_motion_priority(index,record,excluded)
    rows=get(record,"motion_priority",())
    active=get(record,"motion_priority_version",0)===1
    !isnothing(excluded) && !active && error("Unversioned motion priority exclusion")
    isempty(rows) && return nothing
    active || error("Unregistered motion priority")
    seen=Set{Tuple{String,String}}()
    for r in rows
        key=(r.reader,r.target)
        key ∉ seen && r==motion_priority_read(index,key...,r.payment,excluded) ||
            error("Changed paid motion service before dispatch")
        push!(seen,key)
    end
    return nothing
end
