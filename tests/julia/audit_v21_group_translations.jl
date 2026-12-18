# Offline transfer of frozen set hypotheses. Reads only original public events.
include("v14_recorded_click_programs.jl")

function group_audit(source,target,output)
    !ispath(output) && realpath(source)!=realpath(target) || error("Need two sessions and a fresh output file")
    catalog=T.read_json(joinpath(@__DIR__,"../../config/official-public25-sources.json"))
    game,train=confirmed_prefix(source,typemax(Int),catalog)
    viewof(o)=T.EndpointView(last(o.frames),T.public_components(last(o.frames)))
    comparable(a,b)=a.guid==b.guid && a.levels_completed==b.levels_completed &&
        b.full_reset!==true && a.state=="NOT_FINISHED" && size(last(a.frames))==size(last(b.frames))
    frozen=Dict{String,NamedTuple}()
    sources=NamedTuple[]
    for (pre,post) in zip(train,Iterators.drop(train,1))
        a,b=pre.observation,post.observation
        comparable(a,b) && b.action["id"] in 1:6 || continue
        left=viewof(a)
        binding=T.transition_binding(b.action,left.groups)
        isnothing(binding) && continue
        trigger=(a.levels_completed,b.action["id"],binding.profile)
        layer=T.synthesize_effect_programs(left,viewof(b))
        for rule in layer.compositions
            term=only(first(rule.parts).selectors)
            term.kind=="group_translation" || continue
            syntax=T.support_syntax(rule)
            key=T.semantic_hash([trigger,0,"support-expression",syntax])
            input=T.endpoint_input(rule,left,binding.origin)
            @assert !any(isnothing,input)
            signature=T.semantic_hash(input)
            push!(sources,(;key,trigger,syntax,signature,event=post.event["event_id"]))
            frozen[key]=(;rule,trigger)
        end
    end
    other,test=confirmed_prefix(target,typemax(Int),catalog)
    @assert game==other && train[1].observation.guid!=test[1].observation.guid
    predictions=NamedTuple[]
    for (pre,post) in zip(test,Iterators.drop(test,1))
        a,action=pre.observation,post.event["action"]
        left=viewof(a)
        binding=T.transition_binding(action,left.groups)
        isnothing(binding) && continue
        for (key,model) in sort!(collect(frozen);by=first)
            model.trigger==(a.levels_completed,action["id"],binding.profile) || continue
            rule=model.rule
            inputs=T.endpoint_input(rule,left,binding.origin)
            mapping=nothing
            if any(isnothing,inputs)
                action["id"] in 1:5 || continue
                next=T.translated_role_candidate(rule,left)
                isnothing(next) && continue
                rule=next.rule
                mapping=(;next.binding,syntax=T.support_syntax(rule))
                inputs=T.endpoint_input(rule,left,binding.origin)
            end
            expected=T.endpoint_expectation(rule,inputs,left,binding.origin)
            signature=T.semantic_hash(inputs)
            trial=(;key,signature,mapping,before=pre.event["event_id"],action,
                claim=[c.cells for c in expected.claims])
            # The target response enters only the settlement.
            b=post.observation
            status=comparable(a,b) ? T.endpoint_agreement(rule,expected,left,viewof(b)).status : :unknown
            push!(predictions,(;trial...,event=post.event["event_id"],status))
        end
    end
    open(output,"w") do io
        T.JSON.print(io,(;game,scope="offline_set_translation",sources,predictions))
    end
    println(game," ",length(frozen)," ",length(predictions))
end
group_audit(ARGS...)
