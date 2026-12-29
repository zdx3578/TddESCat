@testset "既有能力尚未结清的输出不参与学习，已结算的动态端口是新问题" begin
    k=T.OnlineKnowledge()
    id=T.publish_revision!(k,episode("source",1),episode("second",5;op=1)).id
    frame=fill(UInt8(1),1,1)
    function tick(seq,a,outcomes;status="settled",question="anonymous")
        before="p$(seq-1)"
        event="p$seq"
        command=(a,-1,-1)
        count=length(outcomes)
        program=(;roots=collect(5:4+count))
        proof=(;program,question,definition="code")
        issue=(;before,command,proof,edits=[[(1,2)],[(1,3)]],plan=(;needed=[1,1]),seal="frozen")
        decision_record=Dict{String,Any}("capability"=>issue)
        plan=T.freeze_generated_methods(k,frame,before,command,seq;decision_record)
        values=status=="settled" ? (;totals=outcomes) : nothing
        closed=(;status,values,before,event,definition=proof.definition,seal=issue.seal)
        T.settle_generated_methods!(k,plan,frame,frame,event,event;decision_record,capability=closed)
    end
    # The output ordinal can exceed the number of visible pixels.
    tick(20,1,[0,0,0,0])
    r=tick(21,2,[0,0,0,1])
    @test only(r.repairs).method==id
    @test only(r.repairs).members==[4] && only(r.repairs).purpose===:aggregate
    q=tick(22,1,[0,0,0,0])
    @test only(q.uses).status===:supported && only(q.uses).new_role
    partial=tick(23,2,[0,0,0,1];status="partial")
    @test only(partial.uses).status===:unknown && isempty(partial.repairs)
    @test !only(partial.uses).new_role && !only(partial.uses).unseen
    @test T.verify_revision_tasks(T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k)))))
    @test isempty(tick(24,2,[0,0,0,1];question="different").uses)
end
