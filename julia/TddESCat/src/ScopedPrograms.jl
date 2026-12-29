# A question persists across definition changes. The binding includes this
# command and prefix. A provider's proof carries its own evidence even when
# another provider has exactly the same finite image.
program_digest(x)=semantic_hash(parse_json(JSON.json(x)))
program_field(x,k)=x isa AbstractDict ? x[String(k)] : getproperty(x,k)
program_command(x)=Tuple(program_field(x,:command))

function phase_call(invention,before,command)
    program_command(invention)==command || error("Different phase command")
    participation=String(program_field(invention,:participation))
    calls=program_field(program_field(invention,:menu),:calls)
    bound=filter(c->program_command(c)==command,calls)
    if isempty(bound)
        participation=="no_method" || error("Missing bound phase call")
        return nothing
    end
    length(bound)==1 || error("Repeated phase call")
    call=only(bound)
    participation=="same_command" || (participation in ("primary_experiment","shared_experiment") &&
        program_field(call,:proposed)===true) || error("Unproposed phase consumer")
    response=program_field(call,:response)
    scope=program_field(response,:scope)
    program_field(scope,:before)==before && program_command(scope)==command ||
        error("Phase call changed its cutoff")
    response
end

# Dictionary indices are local to this dispatch. A binding's identity
# depends only on its own evidence and maps, not the order or presence
# of other successful explanations.
function scoped_quotient_readers(diagram,reads,port,targets)
    rows=program_field(diagram,:rows)
    !isempty(rows) && allunique(last(r) for r in rows) &&
        all(r->length(r)==2 && all(in(reads),r),rows) || error("Unbound quotient rows")
    paths=program_field(diagram,:paths)
    seals=map(program_digest,paths)
    inputs=map(program_field(diagram,:readers)) do entry
        id,alias,value=entry
        path=paths[id]
        arrows=program_field(path,:arrows)
        sink=isempty(arrows) ? 1 : last(arrows)[2]
        program=program_field(path,:nodes)[sink][alias]
        (;program,value,path=seals[id])
    end
    templates=program_field(diagram,:templates)
    factors=map(program_digest,program_field(diagram,:factors))
    base=program_digest([port,targets,rows])
    function apply(item)
        pattern=templates[program_field(item,:template)]
        selected=[inputs[i] for i in program_field(item,:inputs)]
        factor=factors[program_field(item,:factor)]
        definition=program_digest([program_field(pattern,:scope),program_field(pattern,:reference),
            [r.program for r in selected],[r.value for r in selected],program_field(pattern,:answer)])
        proof=(base,[r.path for r in selected],factor,definition)
        definition,proof
    end
end

function scoped_applications(decision)
    before=decision["before_ref"]
    cmd=action_key(decision["action"])
    rows=NamedTuple[]
    function bind(reader,role,question,definition,material,slot)
        binding=program_digest([before,cmd,material])
        id=semantic_hash([question,definition,binding,reader,role])
        push!(rows,(;id,question,definition,binding,reader,role,slot))
    end
    adjacent=get(decision,"adjacent_effect",nothing)
    bindings=get(decision,"quotient_bindings",())
    version=get(decision,"quotient_path_version",0)
    version===0 || version===1 || error("Unknown quotient application protocol")
    if !isnothing(adjacent)
        forecast=program_field(adjacent,:forecast)
        program_field(adjacent,:before)==before && program_command(forecast)==cmd ||
            error("Different final quotient command")
        q=response_field(forecast,:quotient)
        route=program_field(adjacent,:route)
        selected=program_field(adjacent,:adopted) && !isnothing(response_field(route,:quotient))
        if selected
            Tuple(program_field(route,:proposal))==cmd && Tuple(program_field(route,:baseline))!=cmd &&
                program_field(route,:changed) || error("Quotient did not change the issued command")
        end
        targets=selected ? Set(Tuple(x) for x in program_field(route,:target)) : Set{Tuple}()
        expected=isnothing(q) ? 0 : Int(program_field(q,:enabled))+length(program_field(q,:applied))
        length(bindings)==expected || error("Lost applied quotient")
        if expected>0
            net=Set(Base.tail(Tuple(x)) for x in program_field(forecast,:edits) if first(x)==0)
            occupied=Set(e[1:2] for e in net)
            reads=Set(program_field(forecast,:reads))
            for (i,b) in pairs(bindings)
                kind=program_field(b,:kind)
                (kind=="endpoint" && i==1 && program_field(q,:enabled) ||
                    kind=="member" && (i>1 || !program_field(q,:enabled))) || error("Unbound quotient kind")
                output=Tuple.(program_field(b,:targets))
                port=program_field(b,:port)
                used=kind=="endpoint" ? Set(output)==net && (!isempty(net) || program_field(forecast,:expects_empty)) :
                    !isempty(output) && all(e->e[3]==e[4] ? e[1:2] ∉ occupied : e in net,output)
                hit=selected && any(e->(0,e...) in targets,output)
                role=!used ? "replaced" : hit ? "selected_experiment" : "prediction"
                question=program_digest(["quotient",kind,cmd[1],port])
                diagram=response_field(b,:diagram)
                (version===1)==!isnothing(diagram) || error("Missing or unexpected quotient diagram")
                apply=isnothing(diagram) ? nothing : scoped_quotient_readers(diagram,reads,port,output)
                active=program_field(b,:active)
                isempty(active) && error("Missing applied quotient definition")
                for item in active
                    if !isnothing(apply)
                        definition,proof=apply(item)
                        bind(kind,role,question,definition,proof,i)
                        continue
                    end
                    sources=program_field(item,:sources)
                    !isempty(sources) && issubset(sources,reads) || error("Unbound quotient proof")
                    definition=program_digest([program_field(item,k) for k in (:scope,:reference,:axes,:values,:answer)])
                    bind(kind,role,question,definition,(port,output,sources),i)
                end
            end
        end
    elseif !isempty(bindings)
        error("Quotient use without a forecast")
    end
    invention=get(decision,"effect_invention",nothing)
    if !isnothing(invention)
        call=phase_call(invention,before,cmd)
        if !isnothing(call)
            seal=program_field(call,:seal)
            parts=program_field(program_field(call,:trace),:parts)
            audience=only(c for c in program_field(program_field(invention,:menu),:calls) if program_command(c)==cmd)
            tested=Set(program_field(r,:definition) for r in response_field(audience,:repairs,()))
            participation=String(program_field(invention,:participation))
            for (i,p) in pairs(parts)
                cells=program_field(p,:cells)
                release=response_field(p,:release)
                (isempty(cells) || (!isnothing(release) && program_field(program_field(release,:fit),:status)=="blocked")) &&
                    continue
                admission=program_field(p,:admission)
                role=if !isnothing(admission)
                    participation
                elseif program_field(p,:definition) in tested && participation!="same_command"
                    participation=="primary_experiment" ? "primary_validation" : "shared_validation"
                else
                    "same_command"
                end
                phase=program_field(p,:phase)
                question=program_digest(["phase",cmd[1],phase,program_field(p,:old)])
                bind("phase",role,question,program_field(p,:definition),
                    (seal,admission,phase,program_field(p,:old),program_field(p,:value),cells),i)
            end
        end
    end
    if get(decision,"scoped_use_version",0)==6
        haskey(decision,"capability")==haskey(decision,"generated_reads") || error("Incomplete finite portfolio")
    elseif haskey(decision,"capability")
        error("Unversioned capability")
    end
    if haskey(decision,"capability")
        for c in portfolio_dispatch(decision["capability"],before,cmd)
            bind(c.reader,c.role,c.question,c.definition,c.material,c.slot)
        end
    end
    allunique(r.id for r in rows) || error("Repeated program use")
    rows
end

function finalize_scoped_uses!(decision,index;memory=nothing)
    get(decision,"scoped_use_version",0) in (5,6) || return decision
    frozen=decision["scoped_uses"]
    history=scoped_prior_reads(index,frozen)
    if !isnothing(memory) && haskey(decision,"adjacent_effect")
        groups=AdjacentEffects.paid_quotient_bindings(memory,decision["adjacent_effect"].forecast;
            diagrams=get(decision,"quotient_path_version",0)===1)
        isempty(groups) || (decision["quotient_bindings"]=groups)
    end
    rows=scoped_applications(decision)
    hasproperty(frozen,:applications) && frozen.applications!=rows && error("Rewritten program audience")
    history==get(decision,"scoped_history",NamedTuple[]) || error("Changed scoped read before issue")
    decision["scoped_uses"]=merge(frozen,(;applications=rows))
    decision
end

function verify_program_dispatch(record)
    get(record,"scoped_use_version",0) in (5,6) || return
    rows=program_field(record["scoped_uses"],:applications)
    program_digest(rows)==program_digest(scoped_applications(record)) || error("Changed frozen program use")
end

function scoped_program_receipts(decision,event,adjacent,invention,before,after;capability=nothing)
    decision["before_ref"]==event["before_ref"] && action_key(decision["action"])==action_key(event["action"]) ||
        error("Unpaid program prefix")
    verify_program_dispatch(decision)
    uses=program_field(decision["scoped_uses"],:applications)
    settlements=NamedTuple[]
    phases=get(decision,"effect_invention",nothing)
    if !isnothing(phases)
        isnothing(invention) && error("Missing phase settlement")
        call=phase_call(phases,event["before_ref"],action_key(event["action"]))
        parts=isnothing(call) ? () : program_field(program_field(call,:trace),:parts)
        actual=program_field(invention,:parts)
        seal=program_field(invention,:seal)
        seal==(isnothing(call) ? nothing : program_field(call,:seal)) && length(actual)==length(parts) ||
            error("Different phase response")
        if !isnothing(call)
            judgment=program_field(invention,:judgment)
            program_field(judgment,:event)==event["event_id"] && program_field(judgment,:seal)==seal ||
                error("Phase response belongs to another event")
        end
    elseif !isnothing(invention)
        error("Unsolicited phase settlement")
    end
    haskey(decision,"adjacent_effect")==!isnothing(adjacent) || error("Missing adjacent settlement")
    haskey(decision,"capability")==!isnothing(capability) || error("Missing finite payment")
    if !isnothing(capability)
        program_field(capability,:seal)==program_field(decision["capability"],:seal) &&
            program_field(capability,:event)==event["event_id"] &&
            program_field(capability,:before)==event["before_ref"] &&
            length(program_field(capability,:uses))==count(r->program_field(r,:role)=="settlement",uses) ||
            error("Substituted capability settlement")
    end
    assessed=Dict{Int,String}()
    for row in uses
        slot=program_field(row,:slot)
        status=if program_field(row,:role)=="settlement"
            use=program_field(capability,:uses)[slot]
            answer=program_field(use,:answer)
            status=!isnothing(answer) && program_field(answer,:missing)==0 ? "supported" : "unreadable"
            program_field(row,:reader)==program_field(use,:reader) && program_field(row,:id)==program_field(use,:id) &&
                program_field(use,:status)==status || error("Changed finite audience")
            status
        elseif program_field(row,:reader)=="phase"
            proof=actual[slot]
            program_field(proof,:definition)==program_field(row,:definition) || error("Wrong phase consumer")
            String(program_field(proof,:status))
        elseif program_field(row,:role)=="replaced"
            "not_issued"
        elseif program_field(adjacent,:status)!="settled"
            "unreadable"
        else
            get!(assessed,slot) do
                group=decision["quotient_bindings"][slot]
                if program_field(group,:kind)=="endpoint"
                    return program_field(adjacent,:exact) ? "supported" : "refuted"
                end
                frame=last(before.frames)
                final=last(after.frames)
                matched=true
                for (x,y,old,value) in program_field(group,:targets)
                    frame[y+1,x+1]==old || error("Changed member preimage")
                    matched &= final[y+1,x+1]==value
                end
                matched ? "supported" : "refuted"
            end
        end
        push!(settlements,(;use=program_field(row,:id),status))
    end
    settlements
end
