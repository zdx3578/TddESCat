module ResponseRoundTests
using TddESCat, Test
const T=TddESCat
const A=T.AdjacentEffects
const N=T.NativeActionCategory

function supplier(id,command;version=string(id),attempts=0,width=2,contexts=1,x=1)
    origin=(x,2)
    subject=(version,origin,1)
    target=A.Edit[(x,y,4,1) for y in 2:width+1]
    question=T.service_question_key(:operational,subject)
    owner=T.service_question_key(:operational,(question,command))
    priority=(Int(attempts==0),Int(contexts>1),0,0,contexts,width,-attempts)
    row=(;slot=id,command,origin,priority,group=1,target=T.semantic_hash(target),admitted=true,
        experiment=contexts>1 ? :local_repeat : :probe,question,supplier=owner)
    offer=(;command,origin,priority,group=1,targets=target,positive=[1],negative=[2])
    (;row,subject,offer)
end

function decide(offers;service=T.ServiceRound(),locked=false,unvisited=false,other=1,
                revisits=nothing,source=true,history=false,confirmation=nothing)
    base=(action=Dict("id"=>other),reason="uncovered",unvisited=unvisited)
    temporal=(;action=Dict("id"=>4),intent=:test_history_response,
        obligation=(;history=(;ticket="history",continuation=false,window=2,answer="unknown")))
    relation=history ? [temporal] : nothing
    T.task_arbitration(base,nothing,nothing,relation,nothing;program=false,continuing_contact=false,
        conditional=locked,object_probes=false,service,action_comparison=true,action_tradeoffs=true,
        compatible_service_votes=true,coverage_service=true,protect_opportunities=true,
        remaining_actions=7,experiment_deadline_version=1,source_routes=source,scope_rotation_version=1,
        spatial_start_version=1,operational_offers=offers,confirmation,science_scope=(;before_ref="prefix"),revisits)
end

function export_row(a,s,revisits)
    arb=(;a.candidates,a.round,a.ready,a.served,a.ranking_ready,a.service_index,a.choice,a.source_replay,
        a.history_starts,a.history_continuations,a.branch_continuations,a.spatial_starts,
        a.visual_continuations,a.coverage_start,service_vote_version=1,spatial_start_version=1,
        comparison=a.action_comparison_report,comparison_before="prefix",remaining_actions=7,experiment_deadline_version=1,
        revision_service_version=4,coverage_service_version=1,action_comparison_version=3,scope_rotation_version=1,revisits)
    isnothing(a.native_agenda) || (arb=merge(arb,(;a.native_agenda)))
    (;arb,previous=sort!(collect(s.remaining)),s.number)
end

@testset "独立供应与同令去重，全局作用试验保留受保护任务" begin
    first=supplier(1,(2,-1,-1))
    winning=supplier(2,(5,-1,-1);contexts=3)
    duplicate=supplier(3,(5,-1,-1);contexts=3)
    click=supplier(4,(6,3,1))
    alternate=supplier(5,(6,7,3);version="4")
    all=[first,winning,duplicate,click,alternate]
    result=decide(all)
    @test result.choice.source===:operational && !result.choice.control && result.choice.action==Dict("id"=>5)
    @test length(result.served)==2
    @test result.service_vote_counts[(5,-1,-1)]==1
    @test length(result.source_replay.contrasts)==1
    choice=only(result.source_replay.contrasts)
    @test choice.source===:operational && choice.changed_command && choice.replay.choice.action==Dict("id"=>1)
    @test choice.removed==[2,3,4,5,6]
    @test hasproperty(result.action_comparison_report,:operational_experiment)
    @test result.action_comparison_report.operational_experiment.version==1
    @test result.choice==decide(all;source=false).choice
    @test decide([click,alternate]).choice.action==T.click_action((3,1))
    @test !only(decide([first];other=2).source_replay.contrasts).changed_command
    @test_throws ErrorException decide([first,first])
    @test_throws ErrorException decide([merge(first,(row=merge(first.row,(;admitted=false)),))])
    @test_throws ErrorException decide([merge(first,(row=merge(first.row,(;target="changed")),))])
    request=(;origin="pending",action=Dict("id"=>3),mode=:sequential)
    protected=decide(all;confirmation=request)
    confirm=only(p for p in protected.candidates if p.source===:repeat_confirmation)
    @test confirm.ready && confirm.question in protected.ranking_ready
    @test !hasproperty(protected.action_comparison_report,:operational_experiment)
    @test count(p->p.source===:operational,protected.candidates)==length(all)
    @test !isempty(protected.source_replay.contrasts)
    pending=T.ServiceRound()
    push!(pending.remaining,winning.row.question)
    pending.number=1
    overdue=decide(all;confirmation=request,service=pending)
    @test confirm.question ∉ overdue.ranking_ready
    @test overdue.choice.question==winning.row.question
    pool=NamedTuple[]
    for mode in (:ordinary,:coverage,:locked,:history,:pending,:same,:resolved,:alternative,:parameter,:one)
        s=T.ServiceRound()
        previous=mode==:resolved ? (;resolved=[(2,-1,-1),(5,-1,-1)]) : nothing
        if mode==:pending
            push!(s.remaining,only(decide([]).candidates).question)
            s.number=1
        end
        offers=mode==:alternative ? [first] : mode==:parameter ? [click,alternate] :
            mode==:one ? [winning] : all
        options=(;service=s,locked=mode==:locked,unvisited=mode==:coverage,
            history=mode==:history,other=mode==:same ? 5 : 1,revisits=previous)
        a=decide(offers;options...)
        b=decide([];options...)
        gone=only(a.source_replay.contrasts)
        @test gone.replay.choice==(question=b.choice.question,action=b.choice.action)
        @test gone.replay.eligible==b.ranking_ready && gone.round==b.round
        @test gone.changed_command==(a.choice.action!=b.choice.action)
        @test a.choice.question in a.served && isempty(s.receipts) && isempty(s.pending)
        @test count(==(:selected),T.dispatch_inventory(a,"prefix",a.choice.action).decisions)==1
        if mode in (:coverage,:locked,:history)
            @test a.choice.action==b.choice.action
            @test !hasproperty(a.action_comparison_report,:operational_experiment)
        elseif mode==:resolved
            @test a.choice.action["id"]==6
        elseif mode==:same
            @test !gone.changed_command
        end
        push!(pool,export_row(a,s,previous))
    end
    isempty(ARGS) || T.atomic_json(only(ARGS),pool)
end
end
