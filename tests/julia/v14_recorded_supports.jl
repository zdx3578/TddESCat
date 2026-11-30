include("v14_recorded_click_programs.jl")

function recorded_supports(public,limit,catalog,work)
    game,entries=confirmed_prefix(public,limit,catalog)
    memory=T.TransitionMemory()
    witnesses=Dict{String,Any}()
    for (a,b) in zip(entries,Iterators.drop(entries,1))
        old,new=a.observation,b.observation
        new.action["id"]==0 && continue
        T.receipt_query_boundary(old,new).reason==:continuous || continue
        l,r=last(old.frames),last(new.frames)
        before,after=T.EndpointView(l,T.public_components(l)),T.EndpointView(r,T.public_components(r))
        binding=T.transition_binding(new.action,before.groups)
        isnothing(binding) && continue
        origin=binding.origin
        trigger=(old.levels_completed,new.action["id"],binding.profile)
        prev,event=a.event["event_id"],b.event["event_id"]
        context=T.relation_context(old)
        # Re-bind definitions constructed on earlier real events before looking
        # up the current response. A model conflict is available from l alone.
        for t in T.transition_trials(memory,old,new.action,before,context)
            candidate=T.transition_candidate(memory,t)
            candidate.rule isa T.JointSupportTransform || continue
            c=t.expected
            if c.conflict
                for w in c.conflicts
                    @assert length(w.parts)>=2 && reduce(&,w.masks;init=Int(typemax(UInt16)))==0
                end
                get!(witnesses,"inconsistent_assignment",(;source=candidate.witnesses,before=prev,current=event,c.conflicts))
            elseif !isempty(c.pending) && any(q->q.independent,T.endpoint_ports(candidate.rule,c))
                get!(witnesses,"partially_readable",(;source=candidate.witnesses,before=prev,current=event))
            end
        end
        l==r && continue
        T.queue_supports!(memory,before,after,trigger,0,origin,event,prev,context)
        T.expand_support_transitions!(memory,work)
        for (key,candidate) in memory.candidates
            rule=candidate.rule
            rule isa T.JointSupportTransform && event in candidate.witnesses || continue
            colors=[(p.input_color,p.query_color) for p in rule.parts]
            allunique(colors) && continue
            inputs=T.endpoint_input(rule,before,origin)
            c=T.endpoint_expectation(rule,inputs,before,origin)
            v=T.endpoint_agreement(rule,c,before,after)
            v.status==:established || continue
            sets=[Set((x,y) for (x,y,pos,value) in p.cells if pos==1 && l[y+1,x+1]!=r[y+1,x+1]) for p in c.claims]
            any(i<j && colors[i]==colors[j] && !isempty(setdiff(sets[i],sets[j])) && !isempty(setdiff(sets[j],sets[i]))
                for i in eachindex(sets),j in eachindex(sets)) || continue
            @assert length(c.write_set)==length(unique(c.write_set)) && c.known<=length(c.write_set)
            get!(witnesses,"same_color_distinct_parts",(;source=prev,event,key,sizes=length.(sets),known=c.known))
        end
    end
    return (;game,receipts=length(entries)-1,candidates=length(memory.candidates),outstanding=length(memory.joint_frontier),witnesses)
end
if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)>=3 || error("Supply confirmed-command limit, work per receipt and original public archives")
    catalog=T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    for path in ARGS[3:end]
        println(T.JSON.json(recorded_supports(abspath(path),parse(Int,ARGS[1]),catalog,parse(Int,ARGS[2]))))
        flush(stdout)
    end
end
