"""Recover an answer shared by failed, neighboring extrapolations.

A question supplies complete legal commands and the measured origin of
each proposed program. Only already closed questions provide answers.
Every occurrence belongs to one verified scope. Retired evidence can
never turn a previously issued command into an unseen one.
"""
function repair_region(scope,questions,receipts;retired=String[])
    !isempty(scope) || error("Missing scope")
    by_command=Dict(q.command=>q for q in questions)
    length(by_command)==length(questions) && all(q->legal(q.command),questions) ||
        error("Repeated or illegal question")
    used=Set{Command}()
    seen=Set{String}()
    dropped=Set(retired)
    Line=Tuple{String,Int,Int,Int,Int}
    lines=Dict{Command,Vector{Line}}()
    alternatives=Dict{Command,Vector{String}}()
    for q in questions
        c=q.command
        labels=sort!(unique(String[z.id for z in q.options]))
        !isempty(labels) && all(!isempty,labels) || error("Unidentified alternative")
        alternatives[c]=labels
        ports=Line[]
        for z in q.options
            r=z.origin
            legal(r) && c[1]==r[1] && abs(c[2]-r[2])+abs(c[3]-r[3])==1 ||
                error("Missing adjacent witness")
            k=c[2]!=r[2] ? 2 : 3
            push!(ports,(z.id,c[1],k,c[k]-r[k],c[k]))
        end
        lines[c]=sort!(unique(ports))
    end
    # Index only observed crossings with an outstanding application.
    for r in receipts
        r.scope==scope && haskey(by_command,r.command) && r.command ∉ used &&
            !isempty(r.event) && r.event ∉ seen && !isempty(r.answer) ||
            error("Duplicate or foreign settlement")
        push!(seen,r.event)
        push!(used,r.command)
    end
    targets=Set{Line}()
    for q in questions
        q.command in used || union!(targets,lines[q.command])
    end
    events=Dict{Line,Vector{String}}()
    triggers=Dict{Line,Vector{String}}()
    outputs=Dict{Line,Set{String}}()
    observed=Line[]
    answers=String[]
    for row in receipts
        row.event in dropped && continue
        claims=alternatives[row.command]
        failed=length(claims)>1 && row.answer ∉ claims
        for port in lines[row.command]
            port in targets || continue
            push!(get!(events,port,String[]),row.event)
            failed && push!(get!(triggers,port,String[]),row.event)
            push!(get!(outputs,port,Set{String}()),row.answer)
            push!(observed,port)
            push!(answers,row.answer)
        end
    end
    # CAP checks that the answer factors through a proposed crossing.
    if !isempty(observed)
        if !isnothing(N.CHANNEL[])
            cells=N.projection(N.labels(observed),N.labels(answers),ones(Int,length(observed)))
            all(cells.failed[i]==Int(length(outputs[t])>1) for (i,t) in pairs(observed)) ||
                error("Incompatible answer partition")
        elseif !isnothing(LIVE_AUTHORITY[])
            error("Missing native action category")
        end
    end
    claims=NamedTuple[]
    for cmd in sort!(collect(setdiff(keys(by_command),used)))
        proposals=alternatives[cmd]
        proofs=NamedTuple[]
        for port in lines[cmd]
            haskey(triggers,port) && length(events[port])>=2 && length(outputs[port])==1 || continue
            answer=only(outputs[port])
            push!(proofs,(;port,answer,events=sort(events[port]),triggers=sort(triggers[port])))
        end
        labels=unique(String[p.answer for p in proofs])
        length(labels)==1 && only(labels) ∉ proposals || continue
        answer=only(labels)
        id=semantic_hash((scope,cmd,proposals,answer,proofs))
        push!(claims,(;id,command=cmd,prior=proposals,answer,proofs))
    end
    (;claims,active=length(events),conflicts=count(v->length(v)>1,values(outputs)),asked=length(questions),
        paid=length(used),retracted=length(intersect(seen,dropped)))
end
