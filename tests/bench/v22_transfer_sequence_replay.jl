# Historical controls expose only the original hold and composition.
# No trajectory or candidate list is synthesized for the action selector.
include("v22_transfer_recheck.jl")

function projection(state,frame,q,seal)
    cmd=Tuple(q["command"])
    prior=V.questions(state,frame,cmd).trials
    trials=V.issued_trials(state,frame,cmd)
    prior==trials[1:length(prior)] && all(t->!hasproperty(t,:kind),prior) ||
        error("Predictive continuation entered control candidates")
    issued=answer(state,cmd,frame,trials,q["primary"],seal)
    ordinary=isempty(prior) ? V.Edit[] : answer(state,cmd,frame,prior,q["primary"],seal).extra
    (;issued,ordinary)
end

T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
    path,result=ARGS
    function run(channels,arm)
        p=(;contract=Dict("arm"=>arm),table=V.Row[])
        replay(channels,p,arm;freeze=projection,pay=true)
    end
    sealed=open(stream->run(stream,"sealed"),path)
    cold=open(stream->run(stream,"cold"),path)
    T.atomic_json(result,(;sealed,cold))
end
