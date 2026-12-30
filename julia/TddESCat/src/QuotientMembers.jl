# A common subobject is the whole input port, not a chosen example pixel.
# The old and new labels name the roles, not an enduring object. A click
# also binds a one-member role without leaking its eventual outcome.
const MemberScope=Tuple{QuotientScope,Symbol,Int,Int}
mutable struct MemberQuotients
    ports::Vector{EffectPort}
    samples::Dict{MemberScope,Vector{QuotientSample}}
    rules::Dict{MemberScope,QuotientBank}
end
MemberQuotients()=MemberQuotients(EffectPort[],Dict(),Dict())

function member_readings(learning,input)
    scope=quotient_scope(input)
    result=Tuple{MemberScope,Vector{Address}}[]
    for port in learning.members.ports
        push!(result,((scope,:port,port.prior,port.outcome),port.sites))
    end
    if input.command[1]==6
        column,row=Base.tail(input.command)
        prior=Int(input.frame[row+1,column+1])
        push!(result,((scope,:point,prior,prior),[(column,row)]))
    end
    result
end

function member_value(sites,observed,edits)
    result=get(edits,first(sites),observed)
    all(site->get(edits,site,observed)==result,sites) ? result : -1
end

function settle_individual_members!(learning,candidates,value)
    for candidate in candidates
        valid=candidate.value==value
        if candidate.invented
            count_quotient!(learning,:invented_member_attempts)
            count_quotient!(learning,:invented_member_correct,Int(valid))
        end
        successes,failures=get(learning.trials,candidate.identity,(0,0))
        learning.trials[candidate.identity]=(successes+Int(valid),failures+Int(!valid))
        count_quotient!(learning,valid ? :member_confirmations : :member_refutations)
    end
end

function learn_members!(learning,input,change,report)
    changed=Dict{Address,Int}((column,row)=>value for (column,row,_,value) in change.endpoint)
    for projected in report.members
        scope,sites=projected.scope,projected.sites
        value=member_value(sites,projected.observed,changed)
        if projected.candidates isa PortBindings
            settle_port_trials!(learning,projected.candidates,value)
        else
            settle_individual_members!(learning,projected.candidates,value)
        end
        # A mixed class is a counterexample to *every* uniform write. It
        # stays in the denominator and is never published as an answer.
        rows=get!(Vector{QuotientSample},learning.members.samples,scope)
        # 256 is the identity function, outside the UInt8 colour range.
        answer=value==projected.observed ? 256 : value
        push!(rows,QuotientSample(input,[(0,0,scope[4],answer)],change.before,change.event))
        length(rows)>=2 || continue
        any(sample->begin
            target=only(sample.endpoint)[4]
            0<=target<256
        end,rows) || continue
        rules=QuotientCatalog()
        fit_quotient!(learning,rows,:port,rules)
        count_quotient!(learning,:member_fits,length(rules))
        learning.members.rules[scope]=rules
    end
end

# With this coordinate of the reading removed, the actual target must
# become ambiguous. A different label on a still-identical response is
# insufficient. A witness is local to this rule, not a global uniqueness claim.
function click_distinction(rule,binding,records,observed,target;input=nothing)
    target==observed && return nothing
    for axis in rule.axes
        axis.program[1:2]==(:relative_cell,:click) || continue
        representative=binding.representative
        raw=axis.program[1:3]
        # A class can include several colours. A concrete control witness
        # must still refer to an original command with this exact reading.
        if length(axis.program)>3 && !isnothing(input)
            reading=quotient_read(input,raw)
            isnothing(reading) && continue
            group=rule.proof.classes[representative]
            representative=findfirst(eachindex(records)) do i
                rule.proof.classes[i]==group && i ∉ rule.unresolved &&
                    quotient_read(records[i].input,(:relative_cell,:click,(0,0)))==observed &&
                    quotient_read(records[i].input,raw)==reading
            end
            isnothing(representative) && continue
        end
        for other in eachindex(rule.proof.classes)
            other in rule.unresolved && continue
            axis.column[other]!=axis.column[representative] || continue
            all(read->read===axis || read.column[other]==read.column[representative],rule.axes) || continue
            answer=only(rule.answers[rule.proof.table[rule.proof.classes[other]]])
            opposite=answer[4]
            (opposite<0 || opposite==target || opposite==answer[3]) && continue
            return (;source=records[representative].event,obstruction=records[other].event,
                offset=axis.program[3],reading=quotient_read(records[representative].input,raw),
                alternate=quotient_read(records[other].input,raw),opposite,support=binding.support)
        end
    end
    nothing
end

# A point program always addresses the clicked site. A transported member
# program also needs a witnessed binding of the WHOLE role to this click.
# Translate both together. Never transfer permission between two equal
# colours at different offsets, or between a whole and a clipped member set.
function member_binding(scope,sites,command)
    (scope[2]===:port && command[1]==6) || return nothing
    sort!(Address[(column-command[2],row-command[3]) for (column,row) in sites])
end

function member_predictions(learning,input,reads)
    projections=NamedTuple[]
    scan=nothing
    for (binding_scope,sites) in member_readings(learning,input)
        observed=binding_scope[4]
        scope=binding_scope[2]===:point ? (binding_scope[1],:point,-1,-1) : binding_scope
        rules=get(learning.members.rules,scope,nothing)
        candidates=NamedTuple[]
        if !isnothing(rules) && !isempty(rules)
            relative=member_binding(scope,sites,input.command)
            read_quotient_sources!(reads,rules)
            isnothing(scan) && (scan=QuotientBindingScan(input))
            if scope[2]===:port && rules isa QuotientCatalog && learning.trials isa QuotientTrials
                push!(projections,predict_port(learning.trials,rules,scan,scope,sites,observed,relative))
                continue
            end
            for rule in bound_quotients(rules,scan,:member)
                binding=bind_quotient(rule,scan)
                isnothing(binding) && continue
                value=only(binding.answer)[4]
                value>=0 || continue
                value==256 && (value=observed)
                identity=(scope,observed,binding.identity)
                isnothing(relative) || (identity=(identity,relative))
                successes,failures=get(learning.trials,identity,(0,0))
                sensitive=scope[2]===:point || any(axis->axis.program[1] in
                    (:current_kind,:click,:displacement,:from_effect),rule.axes)
                verified=successes>0 && failures==0
                distinction=verified && scope[2]===:point ?
                    click_distinction(rule,binding,learning.members.samples[scope],observed,value;input) : nothing
                push!(candidates,(;value,identity,sensitive,verified,distinction,rule,reading=binding.identity,sources=rule.dependencies,
                    invented=any(is_invented_read,rule.axes)))
            end
        end
        unanimous=!isempty(candidates) && allequal(item.value for item in candidates)
        verified=unanimous && any(item->item.verified,candidates)
        value=verified ? first(candidates).value : -1
        sensitive=verified && any(item->item.verified && item.sensitive,candidates)
        invented=verified && any(item->item.verified && item.invented,candidates)
        distinctions=verified ? [item.distinction for item in candidates if !isnothing(item.distinction)] : []
        push!(projections,(;scope,sites,candidates,observed,value,sensitive,invented,distinctions))
    end
    projections
end

# Validate every port atomically, including all overlaps with other ports.
# Missing evidence at a member does not permit clipping the original group.
function integrate_members!(report,visible,extra,eligible,unchanged,contested,series,full)
    claims=Dict{Address,Int}()
    for (column,row,_,value) in visible
        claims[(column,row)]=value
    end
    for edit in extra
        claims[edit[1:2]]=edit[4]
    end
    disagreements=Set{Address}()
    for item in report.members
        item.value<0 && continue
        for site in item.sites
            initial=get!(claims,site,item.value)
            initial!=item.value && push!(disagreements,site)
        end
    end
    additions=Set(extra)
    invented=Set{Edit}()
    held=Set{Address}()
    sensitive=Set(eligible)
    applied=Int[]
    for (i,item) in pairs(report.members)
        item.value<0 && continue
        any(in(disagreements),item.sites) && continue
        if item.value==item.observed
            push!(applied,i)
            union!(held,item.sites)
            continue
        end
        group=Edit[(site...,item.observed,item.value) for site in item.sites]
        any(edit->edit[1:2] in contested || unchanged[edit[2]+1,edit[1]+1] ||
            (full && !(edit in visible || edit in additions)),group) && continue
        push!(applied,i)
        for edit in group
            edit in visible || push!(additions,edit)
            item.invented && push!(invented,edit)
            item.sensitive && (isnothing(series) || !time_explains(series.sequence,(0,edit...))) &&
                push!(sensitive,edit)
        end
    end
    filter!(edit->edit[1:2] ∉ disagreements,sensitive)
    (;extra=sort!(collect(additions)),eligible=sort!(collect(sensitive)),
      held=sort!(collect(held)),invented=sort!(collect(invented)),applied)
end
