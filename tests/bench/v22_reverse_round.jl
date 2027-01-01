"""Exercise the existing question arbiter on one public prefix."""
module ReverseRound
using TddESCat
const T=TddESCat
const R=T.ReverseExperiments
const G=T.GeneratedRoutes
const D=T.GeneratedReads
const A=T.AdjacentEffects

function offer(s,d,menu,coverage;remaining=1,build="test",service=T.ServiceRound(),invalid=Set{String}())
    coverage in menu || error("Missing baseline")
    plan=R.prepare!(s,d,menu,build,remaining;invalid)
    question=R.ballot(plan)
    actions=isnothing(question) ? () : (question,)
    ar=T.task_arbitration((;action=G.action(coverage),reason="coverage"),
        nothing,nothing,nothing,nothing;program=false,conditional=false,
        continuing_contact=false,object_probes=false,open_questions=actions,
        compatible_service_votes=true,source_routes=true,service)
    contracts=T.freeze_question_contracts(ar,(;action=ar.choice.action),d.before,(),nothing)
    issued=R.commit!(s,plan,d,ar,contracts)
    arb=(;ar.choice,ar.round,ar.ready,ar.ranking_ready,ar.served,ar.blocked,ar.endpoint_blocked,
        ar.control_blocked,ar.repair_blocked,ar.repair_bindings,ar.program_binding_offers,
        ar.scientific_readers,ar.retired_controls,contracts)
    selected=T.action_key(ar.choice.action)
    R.authorize(s,issued,d.before,selected,arb;invalid)
    evidence=(;arb...,ar.candidates,source_replay=get(ar,:source_replay,nothing))
    (;issued,arb,selected,service,evidence)
end

function receive(s,d,round,event,command,frames;boundary=:continuous)
    menu=unique(first.(round.issued.plan.header.menu))
    delta=A.action_frame_diff(event,d.before,command,d.frame,frames;menu,boundary)
    r=R.pay!(s,round.issued,delta,round.arb)
    echo=Dict("action"=>G.action(command),"completion"=>"confirmed","event_id"=>event,"before_ref"=>d.before)
    result=T.settle_service!(round.service,round.arb,echo;observations=(;reverse_experiment=r))
    if r.served
        answer=only(p for p in result.questions if p.question==r.question)
        @assert answer.status==(isnothing(r.measured) ? :pending : :resolved)
    end
    r.comparable ? D.advance!(d,delta) : D.begin!(d,event,last(frames))
    r
end
end
