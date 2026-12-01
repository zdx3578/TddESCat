using TddESCat, Test

const T = TddESCat

@testset "A known count domain has member roles even when its membership is empty" begin
    empty_frame = zeros(UInt8,5,5)
    two_members = copy(empty_frame)
    two_members[2,2] = two_members[3,3] = 3
    function bound(frame;id="domain")
        members = filter(group->first(group)[3]==3,T.public_components(frame))
        part = (;family=:count,operand=(;instance=id,members))
        return T.effect_role(part).relation_binding
    end
    empty = bound(empty_frame)
    bound_two = bound(two_members)
    one = T.observed_relation_context(empty_frame,empty,"empty-before")
    two = T.observed_relation_context(two_members,bound_two,"two-before")
    @test isempty(one.context.atoms["member-4"].rows)
    @test one.context.atoms["member-4"].domain_complete
    @test one.subjects[4] == two.subjects[4]
    @test length(two.context.atoms["member-4"].rows) == length(two.context.atoms["member-8"].rows) == 2
    @test length(Set(last.(keys(two.context.atoms["member-8"].rows)))) == 2

    function example(id,frame,binding,verdict)
        return T.AssociationExample(T.MotionExample(id,"before-"*id,2,frame,frame,Int[]),binding,verdict)
    end
    examples = [example("empty",empty_frame,empty,T.proven),
        example("two",two_members,bound_two,T.disproven)]
    predicate = T.construct_relation(examples)
    @test !isnothing(predicate)
    @test any(row->get(row,"relation",nothing)=="domain_membership" && row["pigment"]==3 &&
        row["neighbor_count"]==0,predicate.certificate["candidates"])
    @test T.evaluate_relation_predicate(predicate,empty_frame,empty,"empty-before") == T.proven
    @test T.evaluate_relation_predicate(predicate,two_members,bound_two,"two-before") == T.disproven
    @test T.evaluate_relation_predicate(predicate,empty_frame,bound_two,"unobservable") == T.unknown_truth
    @test T.evaluate_relation_predicate(predicate,empty_frame,bound(empty_frame;id="different"),"unbound-domain") == T.unknown_truth

    index = T.AssociationIndex()
    foreach(e->T.index_association!(index,e),examples)
    T.index_association!(index,example("other",two_members,bound(two_members;id="different"),T.proven))
    @test Set(e.sample.event_id for e in T.recall_associations(index,last(examples))) == Set(["empty","two"])
    saved = T.parse_json(T.JSON.json(T.pack_cognition(index)))
    restored = T.unpack_cognition(saved)
    @test Set(e.sample.event_id for e in T.recall_associations(restored,last(examples))) == Set(["empty","two"])
    @test restored.next_path_depth == index.next_path_depth
end

@testset "Deeper relations continue alongside an existing shallow explanation" begin
    function example(colors,id,verdict)
        frame = repeat(reshape(UInt8.(colors),1,:),3,1)
        support = only(g for g in T.public_components(frame) if first(g)[3]==4)
        sample = T.MotionExample(id,"before-"*id,1,frame,frame,Int[])
        return T.AssociationExample(sample,T.MotionBinding(support,T.anchor(support)),verdict)
    end
    examples = [example([4,2,3,9],"positive",T.proven),example([4,5,3,7],"negative",T.disproven)]
    index = T.AssociationIndex()
    first_answer = T.construct_relation(examples;index)
    @test any(c->c["path_length"] == 1,first_answer.certificate["candidates"])
    @test index.next_path_depth == 3
    restored = T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(index))))
    next_answer = T.construct_relation(examples;index=restored,registered=true)
    @test any(c->c["path_length"] == 3 && c["pigment"] == 9,next_answer.certificate["candidates"])
    @test Set(first_answer.candidates) <= Set(next_answer.candidates)
end
