# Historical bench only. The mother process sends the whole public response
# after the issue, with identifying fields removed. No live client, scorer,
# object labels, future group identifiers or intended targets are installed.
const G=T.GeneratedReads
const A=T.AdjacentEffects

function response(raw,action)
    isempty(intersect(keys(raw),("game_id","guid","answer"))) || error("Unexpected archive identity")
    bytes=collect(codeunits(T.JSON.json(merge(raw,Dict("game_id"=>"anonymous","guid"=>"episode")))))
    T.validate_response(bytes,"anonymous","episode",action),T.content_hash(bytes)
end

function obligations(k,history,obs,cmd,sequence)
    action=first(cmd)==6 ? Dict("id"=>6,"x"=>cmd[2],"y"=>cmd[3]) : Dict("id"=>first(cmd))
    before=history.before
    r=T.freeze_generated_reads(history,k.dependencies,obs,before,action)
    ticket=Dict{String,Any}("action"=>action,"before_ref"=>before,"scoped_use_version"=>T.SCOPED_USE_VERSION)
    if !isnothing(r)
        G.permissions(k.dependencies,obs,before,action,r)
        ticket["generated_read_version"]=r.version
        ticket["generated_reads"]=r
        pair=T.generated_prediction_pair(history,before,action)
        ticket["capability"]=T.freeze_portfolio(k,last(obs.frames),before,action,sequence,pair,r.reads)
    end
    ticket["scoped_uses"]=(;applications=T.scoped_applications(ticket))
    T.verify_program_dispatch(ticket)
    ticket
end

function payment!(k,history,before,after,entry,ticket)
    check=Dict{String,Any}()
    if haskey(ticket,"generated_reads")
        check["generated_reads"]=T.settle_generated_reads!(k.dependencies,before,after,entry,ticket["generated_reads"])
        check["capability"]=T.settle_portfolio!(k,before,after,entry,ticket["capability"])
    end
    calls=T.scoped_program_receipts(ticket,entry,nothing,nothing,before,after;capability=get(check,"capability",nothing))
    check["scoped_settlement"]=(;applications=calls)
    event=entry["event_id"]
    boundary=T.receipt_query_boundary(before,after).history
    if boundary===:continuous
        delta=A.action_frame_diff(event,entry["before_ref"],T.action_key(entry["action"]),last(before.frames),
            after.frames;menu=before.available_actions,progress=(before.levels_completed,after.levels_completed))
        G.advance!(history,delta)
    else
        G.begin!(history,event,last(after.frames))
    end
    (;boundary,check)
end

function collect_answers!(k,plan,obs,after,event,group,ticket,clients)
    T.settle_generated_methods!(k,plan,last(obs.frames),last(after.frames),event,group;
        boundary=clients.boundary,frames=after.frames,decision_record=ticket,
        generated_reads=get(clients.check,"generated_reads",nothing),capability=get(clients.check,"capability",nothing))
end

# Check each distinct emitted program on its first real call per capture.
# No receipt is available here. The unsupported and withdrawn probes cannot
# dispatch an action or become demonstrations in the learner.
function check_schedules!(seen,knowledge,plan)
    rows=NamedTuple[]
    for call in plan.calls
        isnothing(call.method) && continue
        item=T.revision_history(knowledge).active[call.id]
        width=item.functor.width
        key=(item.definition,width,Tuple(item.ports))
        key in seen && continue
        push!(seen,key)
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(item.new))))
        T.term_shape(restored)==T.term_shape(item.new) || error("Lost revision term")
        operands=Union{Int,Nothing}[nothing for _ in 1:width]
        positions=[1;item.ports .+ 1]
        operands[positions]=call.inputs
        sources=[string(call.id,"/",i-1) for i in 1:width]
        absent=copy(operands)
        absent[last(positions)]=nothing
        withdrawn=[first(sources)]
        schedules=NamedTuple[]
        expected=T.revision_key(item.functor,operands)
        for scheme in T.REVISION_SCHEMES
            options=(;sources,generation=call.generation,cache=Dict{Any,Any}())
            work=@timed T.revision_value(item.new,operands,scheme;options...)
            actual=work.value
            resumed=T.revision_value(restored,operands,scheme;options...)
            missing=T.revision_value(restored,absent,scheme;options...)
            denied=T.revision_value(restored,operands,scheme;options...,withdrawn)
            actual.value==expected==resumed.value && actual.status===resumed.status===:evaluated &&
                actual.sources==resumed.sources==missing.sources==denied.sources==sources[sort(positions)] &&
                missing.status===:unknown && denied.status===:withdrawn &&
                actual.effects==resumed.effects==missing.effects==denied.effects==0 ||
                error("A recursive schedule changed a value, refusal or effect")
            push!(schedules,(;scheme,actual.status,actual.value,actual.sources,actual.effects,actual.visits,
                actual.reused,resumed=resumed.value,hits=resumed.reused,unbound=missing.status,
                revoked=denied.status,ns=round(Int,work.time*1e9),bytes=work.bytes))
        end
        push!(rows,(;call.id,call.method,width,item.ports,schedules))
    end
    rows
end
