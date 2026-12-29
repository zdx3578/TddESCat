# A second, read-only client of the *existing* whole-member, intermediate
# obligations. It cannot add a phase, alter an endpoint or own an action.
const PHASE_PROJECTION_RULE="project_declared_full_members_at_announced_phase_else_original/v1"

function projected_answer(d,c,r,invalid)
    sites=Int[site(size(d.frame,2),x,y) for (x,y) in r.members]
    codes=Dict{Vector{Int},Int}()
    labels=Int[]
    offset=(r.phase-1)*length(d.frame)
    values=Vector{Int}[]
    for (i,s) in pairs(d.samples)
        if s.phases<r.phase
            push!(labels,0)  # Absent time competes with every real value.
        else
            inks=Int[read_at(d,i+1,(1,-(offset+p))) for p in sites]
            k=get!(codes,inks) do
                push!(values,inks)
                length(values)
            end
            push!(labels,k)
        end
    end
    q=query(d,c,labels)
    status=q.status=="known" && q.value==0 ? "no_frame" : q.status
    value=status=="known" ? values[q.value] : nothing
    program=semantic_hash((PHASE_PROJECTION_RULE,c,r.phase,r.members,r.prior,q.path,status,value))
    if r.id in invalid || program in invalid
        status=r.id in invalid ? "withdrawn" : "retired"
        value=nothing
    end
    (;program,status,q.path,q.active,value)
end

function projection_id(plan,body)
    "generated-read/projection/"*semantic_hash((plan.before,plan.command,plan.reads,plan.phases,body))
end

# Intersect support for the exact same member set across *all* its phases.
# Store one index into the immutable history, never a future frame address.
function project_phases(d,plan,invalid)
    isempty(plan.phases) && return nothing
    indices=Dict(s.event=>i for (i,s) in pairs(d.samples))
    common=Dict{Vector{Point},BitSet}()
    rows=NamedTuple[]
    for r in plan.phases
        row=projected_answer(d,plan.command,r,invalid)
        support=row.status=="withdrawn" ? BitSet() : !isnothing(row.value) ?
            BitSet(row.active) : BitSet(indices[id] for id in r.sources)
        if haskey(common,r.members)
            intersect!(common[r.members],support)
        else
            common[r.members]=support
        end
        push!(rows,row)
    end
    for (i,r) in pairs(plan.phases)
        support=common[r.members]
        rows[i]=merge(rows[i],(;joint=isempty(support) ? 0 : first(support)))
    end
    body=(;version=1,control=false,rows)
    id=projection_id(plan,body)
    id ∉ invalid || error("Withdrawn phase projection")
    (;body...,id)
end

function projection_permissions(plan,invalid)
    isempty(plan.phases) && return !hasproperty(plan,:phase_projection)
    hasproperty(plan,:phase_projection) || return false
    p=plan.phase_projection
    p.version==1 && p.control===false && p.id ∉ invalid && length(p.rows)==length(plan.phases) &&
        projection_id(plan,Base.structdiff(p,(;id=nothing)))==p.id || return false
    seen=Set{Tuple{Point,Int}}()
    for (r,row) in zip(plan.phases,p.rows)
        (row.status=="withdrawn")== (r.id in invalid) &&
            (row.status=="retired")== (r.id ∉ invalid && row.program in invalid) &&
            (row.status=="known")==!isnothing(row.value) &&
            (isnothing(row.value) || (!isempty(row.active) && length(row.value)==length(r.members))) &&
            allunique(row.active) && all(k->1<=k<length(plan.reads),row.active) &&
            0<=row.joint<length(plan.reads) && r.phase>0 && !isempty(r.members) || return false
        for v in r.members
            (v,r.phase) in seen && return false
            push!(seen,(v,r.phase))
        end
    end
    true
end

projection_counts()=(;raw=Dict{String,Int}(),candidate=Dict{String,Int}(),joint=Dict{String,Int}())
project_add!(table,key,n)=(table[key]=get(table,key,0)+n)

function projected_status(old,offer,actual)
    isnothing(actual) && return "unknown"
    left=old==actual ? "right_" : "wrong_"
    left*(isnothing(offer) ? "missing" : offer==actual ? "right" : "wrong")
end

function projection_settlement!(index,plan,after,ref)
    p=plan.phase_projection
    cells=projection_counts()
    groups=projection_counts()
    counts=Dict{String,Int}()
    reasons=Dict{String,Int}()
    reads=String[plan.reads;ref]
    for (r,row) in zip(plan.phases,p.rows)
        n=length(r.members)
        project_add!(counts,"requests",1)
        project_add!(counts,"announced",n)
        project_add!(reasons,row.status,n)
        if row.status=="withdrawn" || isnothing(after)
            reason=row.status=="withdrawn" ? "withdrawn" : "boundary"
            project_add!(counts,reason,n)
            for key in keys(cells)
                project_add!(cells[key],reason,n)
                project_add!(groups[key],reason,1)
            end
            continue
        end
        push!(reads,r.id)
        row.status=="retired" || push!(reads,row.program)
        old=fill(r.value,n)
        raw=row.value
        candidate=isnothing(raw) ? old : raw
        options=(;raw,candidate,joint=row.joint==0 ? old : candidate)
        actual=r.phase<=length(after.frames) ?
            Int[after.frames[r.phase][y+1,x+1] for (x,y) in r.members] : nothing
        project_add!(counts,"fallback",isnothing(raw) ? n : 0)
        project_add!(counts,"differs",old==candidate ? 0 : n)
        project_add!(counts,"unsupported",row.joint==0 ? n : 0)
        project_add!(counts,isnothing(actual) ? "unavailable" : "comparable",n)
        for (key,offer) in pairs(options)
            project_add!(groups[key],projected_status(old,offer,actual),1)
            for j in eachindex(old)
                answer=isnothing(offer) ? nothing : offer[j]
                observed=isnothing(actual) ? nothing : actual[j]
                project_add!(cells[key],projected_status(old[j],answer,observed),1)
            end
        end
    end
    if !isnothing(after)
        origin=(;kind=:generated_phase_projection,plan.before,plan.command,source=ref,seal=plan.seal,control=false)
        register_consumer!(index,p.id,origin;reads)
    end
    (;p.id,counts,reasons,cells,groups)
end
