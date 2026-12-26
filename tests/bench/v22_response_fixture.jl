function observation(id,prior,frame,action,sequence;menu=[1,2,5,6,7])
    obs=T.PublicObservation("public","admission",[frame],"NOT_FINISHED",0,1,action,menu,false)
    event=Dict("event_id"=>id,"before_ref"=>prior,"sequence"=>sequence,"action"=>action,
        "command_ref"=>"command-"*id,"response_blob"=>"blob-"*id,"completion"=>"confirmed")
    (;event,observation=obs)
end

function record!(knowledge,start,after)
    facts=T.observed_effects(start,after)
    push!(knowledge.trials,T.PublicTrial(T.motion_example(start,after),after.observation.action,facts))
    T.read_action_object!(knowledge.dependencies,start,after,facts.pattern,"read-"*after.event["event_id"],(),Dict())
end
