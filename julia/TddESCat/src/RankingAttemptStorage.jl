# A ranking with many clicks has one ordered catalogue and a short list
# of exceptions per click. A supplement is a distinct, one-command pass.
const RANKING_ATTEMPT_CODEC="public-click-attempts/v1"
const ATTEMPT_COUNTERS=(:active,:dormant,:withdrawn,:protected,:attempted,:programs,:aliases)

function attempt_scope(record,work)
    before=get(record,"before_ref",nothing)
    command=get(record,"command_id",nothing)
    demand=get(record,"count_branch_demand_version",0)
    before isa String && before==response_field(work,:before) && command isa String &&
        response_field(work,:version)===2 && (demand===0 || demand===1) ||
        error("Invalid scalar ranking scope")
    (;before,command,demand=demand===1)
end

function ranking_column_digest(scope,versions,cells)
    semantic_hash((RANKING_ATTEMPT_CODEC,scope.before,scope.command,scope.demand,versions,cells))
end

function check_attempt_names(versions)
    versions isa AbstractVector && !isempty(versions) && allunique(versions) &&
        all(v->v isa String && occursin(r"^mechanism-[0-9a-f]{64}\z",v),versions) ||
        error("Invalid ranking version column")
end

# Each omitted group would use at least 160 bytes. Charge an upper bound
# for every extra key, index, digest and version before changing the wire.
function worthwhile_column(width,n,exceptions)
    width>0 && n>1 && 160*(width*n-exceptions)>80width+40n+24exceptions+320
end

function pack_ranking_attempts(record)
    work=get(record,"scalar_work",nothing)
    isnothing(work) && return record
    response_field(work,:attempt_storage,missing)===missing || error("Expected logical ranking attempts")
    competition=response_field(work,:competition,())
    cells=Tuple[]
    names=nothing
    changed=0
    plain_click=false
    for (i,vote) in pairs(competition)
        groups=response_field(vote,:attempts)
        groups isa AbstractDict && error("Expected logical declaration rows")
        if !(groups isa RankingAttempts)
            action=response_field(vote,:action,())
            plain_click |= !isempty(action) && first(action)==6
            continue
        end
        if isnothing(names)
            names=groups.versions
        end
        action=response_field(vote,:action)
        names===groups.versions && first(action)==6 || error("Mixed ranking columns")
        push!(cells,(i,action,groups.slots,groups.rows))
        changed+=length(groups.rows)
    end
    (isnothing(names) || plain_click) && return record
    worthwhile_column(length(names),length(cells),changed) || return record
    scope=attempt_scope(record,work)
    check_attempt_names(names)
    votes=collect(Any,competition)
    for (i,action,slots,rows) in cells
        groups=response_field(votes[i],:attempts)
        groups.has_demand===scope.demand || error("Changed count demand convention")
        votes[i]=decision_field(votes[i],:attempts,(;slots,rows))
    end
    digest=ranking_column_digest(scope,names,cells)
    header=(codec=RANKING_ATTEMPT_CODEC,versions=names,digest)
    updated=decision_field(decision_field(work,:competition,votes),:attempt_storage,header)
    decision_field(record,:scalar_work,updated)
end

function checked_attempt_slot(row,version,demand)
    row isa AbstractDict && length(row)==8+Int(demand) && haskey(row,"demand")==demand &&
        get(row,"version",nothing)==version &&
        all(k->(x=get(row,String(k),nothing); x isa Int && x>=0),ATTEMPT_COUNTERS) &&
        (!isnothing(get(row,"demand",nothing)) || any(k->row[String(k)]!=0,ATTEMPT_COUNTERS)) ||
        error("Invalid ranking exception")
    row["attempted"]==row["active"]+row["dormant"]+row["withdrawn"] &&
        row["protected"]<=row["active"]+row["withdrawn"] &&
        row["aliases"]<=max(0,row["active"]-1) &&
        (row["protected"]==row["aliases"]==row["dormant"]==0 || row["programs"]>0) &&
        (iszero(row["dormant"]) || row["active"]>0) || error("Changed ranking counts")
end

function expand_ranking_attempts(record)
    work=get(record,"scalar_work",nothing)
    work isa AbstractDict || return record
    competition=get(work,"competition",())
    if !haskey(work,"attempt_storage")
        any(v->get(v,"attempts",nothing) isa AbstractDict,competition) &&
            error("Missing ranking column")
        return record
    end
    header=work["attempt_storage"]
    header isa AbstractDict && length(header)==3 && get(header,"codec",nothing)==RANKING_ATTEMPT_CODEC &&
        effect_question_digest(get(header,"digest",nothing)) && competition isa AbstractVector ||
        error("Invalid ranking column")
    versions=get(header,"versions",nothing)
    check_attempt_names(versions)
    scope=attempt_scope(record,work)
    cells=Tuple[]
    changed=0
    seen=Set{Tuple{Int,Int}}()
    for (i,vote) in pairs(competition)
        groups=get(vote,"attempts",nothing)
        action=get(vote,"action",nothing)
        action isa AbstractVector && length(action)==3 && all(x->x isa Int,action) ||
            error("Invalid ranking action")
        if first(action)!=6
            groups isa AbstractDict && error("Unexpected ranking column")
            continue
        end
        key=(action[2],action[3])
        0<=key[1]<64 && 0<=key[2]<64 && key ∉ seen || error("Invalid ranking click")
        push!(seen,key)
        groups isa AbstractDict && length(groups)==2 &&
            get(groups,"slots",nothing) isa AbstractVector &&
            get(groups,"rows",nothing) isa AbstractVector || error("Missing ranking vote")
        slots,rows=groups["slots"],groups["rows"]
        length(slots)==length(rows) || error("Mismatched ranking positions")
        previous=0
        for (slot,row) in zip(slots,rows)
            slot isa Int && previous<slot<=length(versions) || error("Invalid ranking position")
            checked_attempt_slot(row,versions[slot],scope.demand)
            previous=slot
        end
        push!(cells,(i,action,slots,rows))
        changed+=length(rows)
    end
    worthwhile_column(length(versions),length(cells),changed) &&
        ranking_column_digest(scope,versions,cells)==header["digest"] ||
        error("Changed ranking scope or declaration inventory")
    # Recreate independently editable objects, exactly as an ordinary
    # decision parse. Validate all ordinals and the seal before expansion.
    votes=collect(Any,competition)
    for (i,_,slots,rows) in cells
        attempts=Vector{Any}(undef,length(versions))
        k=1
        for j in eachindex(versions)
            if k<=length(slots) && slots[k]==j
                attempts[j]=deepcopy(rows[k])
                k+=1
            else
                blank=Dict{String,Any}("version"=>versions[j],"active"=>0,"dormant"=>0,"protected"=>0,
                    "programs"=>0,"attempted"=>0,"aliases"=>0,"withdrawn"=>0)
                scope.demand && (blank["demand"]=nothing)
                attempts[j]=blank
            end
        end
        votes[i]=decision_field(votes[i],:attempts,attempts)
    end
    expanded=decision_field(work,:competition,votes)
    delete!(expanded,"attempt_storage")
    decision_field(record,:scalar_work,expanded)
end
