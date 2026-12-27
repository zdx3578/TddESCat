using Test
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
include(joinpath(@__DIR__,"../bench/v22_test_kernel.jl"))
const A=Effects

function example!(worker,index,frame,command,effect;before=nothing)
    id=string(length(index.records)+1)
    change=A.concrete(id,something(before,"root-"*id),command,frame,[effect])
    A.register_response!(worker,index,change,frame;menu=[1,2,3,4,5,6,7])
end

with_test_kernel(only(ARGS)) do worker
    @testset "区分已知作用差异和隔离反证的适用条件" begin
        pattern=A.RolePattern([(0,0,1),(1,0,2)])
        origins=A.Address[(0,0),(3,0),(6,0)]
        function learn(rows)
            examples=A.RoleExample[A.RoleExample(i,origins[b],(a,-1,-1),0,[x,2])
                                   for (i,(a,b,x)) in pairs(rows)]
            A.fit_role(worker,pattern,origins,examples,length(examples))
        end
        # Two effects for exactly the same observable input at the second
        # site. Its rows cannot witness a functional answer at the first.
        rows=[(1,1,1),(2,1,4),(1,2,1),(1,2,4),(2,2,4)]
        restricted=learn(rows)
        @test restricted.axes==[:command,:binding]
        @test restricted.unresolved==2
        @test only(restricted.scope_deletions)==[(1,2,5,3,4),(0,0,1,3,4)]
        @test isnothing(A.role_result(restricted,origins[2],(1,-1,-1),A.OffsetWord(),0))
        @test !isnothing(A.role_result(restricted,origins[1],(1,-1,-1),A.OffsetWord(),0))
        # A third site supplies the missing positive comparison. Preserve
        # the original conflict certificate even when the answer is known.
        both=learn([rows;(1,3,4)])
        @test only(both.scope_deletions)==[(1,2,5,3,4),(1,6,1,3,4)]
        @test isempty(learn(rows[1:2]).scope_deletions)
        alternate=learn([(1,1,1),(1,2,1),(1,2,4)])
        @test only(alternate.scope_deletions)==[(0,0,1,2,3)]
        @test alternate.axes==[:binding]
    end
    @testset "换位后的反例进入下一次拟合，保留内部保持并隔离歧义" begin
        index=A.ResponseIndex()
        first_frame=UInt8[4 2 0 0 0 0]
        other=UInt8[0 0 0 0 4 2]
        ambiguous=UInt8[0 0 4 2 4 2]
        partial=UInt8[0 0 0 0 7 2]
        act=(5,-1,-1); wait=(2,-1,-1)
        example!(worker,index,first_frame,act,UInt8[7 8 0 0 0 0])
        example!(worker,index,first_frame,wait,first_frame)
        example!(worker,index,ambiguous,act,ambiguous)
        predict(index)=A.propose_roles(worker,index,other,[2,5],Dict())
        first_plan=predict(index)
        old=only(first_plan.offers)
        @test old.basis===:translated && old.role.origins==[(0,0)]
        @test old.targets==[(4,0,4,7),(5,0,2,8)]
        @test first_plan.projection.translations==(matched=1,retained=0,covered=0,accepted=0,ambiguous=1,frames=1)
        example!(worker,index,other,act,partial)
        revised=predict(index)
        @test revised.projection.translations==(matched=2,retained=1,covered=0,accepted=1,ambiguous=1,frames=1)
        @test all(o->o.targets!=old.targets,revised.offers)
        example!(worker,index,other,wait,other)
        plan=predict(index)
        offer=only(plan.offers)
        @test offer.basis===:translated && offer.role.origins==old.role.origins
        @test offer.targets==[(4,0,4,7),(5,0,2,2)]
        @test offer.command==act && :binding in offer.role.axes
        @test [e.id for e in offer.role.examples]==[1,2,4,5]
        @test [offer.role.examples[i].id for i in offer.positive]==[4]
        @test "4" in A.role_dependencies(index,offer)
        @test !("3" in A.role_dependencies(index,offer))
        @test plan.projection.translations==(matched=3,retained=2,covered=0,accepted=2,ambiguous=1,frames=1)
        @test length(plan.joint.proofs)==1 && !isempty(plan.joint.retained)
        repeated=predict(index)
        @test repeated.projection.translations.frames==0
        @test repeated.projection.translations.retained==3 && repeated.projection.summary.executed==0
        @test only(repeated.offers).targets==offer.targets
        # Losing one observation cannot leave the exposed binding behind.
        revoked=A.withdraw_response_roots(worker,index,["4"])
        @test isempty(revoked.work.translations)
        @test all(o->o.targets!=offer.targets,predict(revoked).offers)
        @test all(o->o.targets!=offer.targets,A.propose_roles(worker,index,ambiguous,[2,5],Dict()).offers)
    end
    @testset "换位回执不能独立授权新命令或替代来源对照" begin
        index=A.ResponseIndex()
        base=UInt8[4 2 0 0 0 0]
        dest=UInt8[0 0 0 0 4 2]
        effect=UInt8[0 0 0 0 7 2]
        issue(a)=(a,-1,-1)
        review()=A.propose_roles(worker,index,dest,[1,2,5],Dict())
        example!(worker,index,base,issue(5),UInt8[7 8 0 0 0 0])
        example!(worker,index,dest,issue(1),effect)
        example!(worker,index,dest,issue(2),dest)
        unsupported=review()
        @test isempty(unsupported.offers)
        @test unsupported.projection.translations.accepted==2
        @test get(unsupported.counts,:unsupported_translation,0)==1
        # The destination has positive and negative observations. A new
        # source contrast now permits action 5, still never action 1.
        example!(worker,index,base,issue(2),base)
        supported=review()
        @test only(supported.offers).command==issue(5)
        @test [e.id for e in only(supported.offers).role.examples]==[1,2,3,4]
        @test supported.projection.translations.retained==2
        @test supported.projection.translations.frames==0
        # The destination alone cannot revive a source class that has
        # supplied contradictory effects on identical inputs.
        example!(worker,index,dest,issue(5),effect)
        @test only(review().offers).targets==[(4,0,4,7),(5,0,2,2)]
        example!(worker,index,base,issue(5),base)
        @test isempty(review().offers)
    end
    @testset "oriented roles, holes, ties and lost bindings" begin
        sites=[(0,0),(0,2),(1,1)]
        word=A.role_offsets(worker,[sites],[(1,6,0,1),(1,6,-1,0),(1,5,-1,-1)])
        @test word==[[(-1,0),(0,-1),(0,1)],[(-1,0)],A.Address[]]
        @test only(A.inverse_offsets(worker,sites,word[1:1])).points==[(0,1)]
        @test_throws ArgumentError A.role_offsets(worker,[sites],[(1,7,-1,-1)])
        @test_throws ArgumentError A.role_offsets(worker,[sites],[(1,5,0,0)])
        @test_throws ArgumentError A.role_offsets(worker,[[sites;sites]],[(1,6,1,1)])
        @test_throws ArgumentError A.inverse_offsets(worker,sites,[[(-1,0),(0,3)]])
        frame=UInt8[0 0 9 7; 9 1 7 0; 2 9 0 1]
        pattern=A.role_pattern(sites,frame)
        @test only(A.rebind_roles(worker,[pattern],frame)).origins==[(0,0)]
        for s in sites
            clipped=copy(frame)
            clipped[s[2]+1,s[1]+1]=3
            @test isempty(only(A.rebind_roles(worker,[pattern],clipped)).origins)
        end
        mirror=reverse(frame;dims=2)
        @test isempty(only(A.rebind_roles(worker,[pattern],mirror)).origins)
        @test_throws ArgumentError A.rebind_roles(worker,[reverse(pattern)],frame)
    end
    @testset "ordinary action distinguishes full multi-colour response, withdrawal revokes a proposal" begin
        a=UInt8[4 3 4;3 1 3; 2 3 3]
        b=copy(a); b[1,1]=0; b[3,1]=9
        @test A.role_match_cost(a,[(0,0,3),(0,2,2)],(0,0))==(false,1)
        @test A.role_match_cost(a,[(0,0,4),(0,3,2)],(0,0))==(false,2)
        index=A.ResponseIndex()
        example!(worker,index,a,(5,-1,-1),b)
        @test isempty(A.propose_roles(worker,index,a,[2,5],Dict()).offers)
        example!(worker,index,a,(2,-1,-1),a)
        plan=A.propose_roles(worker,index,a,[2,5],Dict())
        offer=only(plan.offers)
        @test plan.projection.summary==(queries=2,executed=1,prior_tests=4,tested=2,bindings=1)
        @test plan.projection.outcome==(status=:reused,avoided=1)
        @test plan.projection.next.through==2 && plan.projection.next.matched==2
        repeated=A.propose_roles(worker,index,a,[2,5],Dict())
        @test only(repeated.offers).targets==offer.targets
        @test repeated.projection.summary.executed==0
        @test repeated.projection.outcome.avoided==2
        restricted=A.withdraw_response_roots(worker,index,["2"])
        @test isempty(restricted.work.scopes) && length(index.work.scopes)==1
        revoked=A.propose_roles(worker,restricted,a,[2,5],Dict())
        @test isnothing(revoked.projection.outcome) && revoked.projection.summary.executed==1
        @test isempty(revoked.offers)
        @test offer.command==(5,-1,-1) && offer.role.axes==[:command]
        @test offer.targets==[(0,0,4,0),(0,2,2,9)]
        @test offer.experiment===:probe
        @test isempty(A.propose_roles(worker,index,a,[5],Dict()).offers)
        @test isempty(A.propose_roles(worker,index,a,[2],Dict()).offers)
        lost=A.propose_roles(worker,index,b,[2,5],Dict())
        @test isempty(lost.offers)
        @test lost.projection.outcome.status===:out_of_scope && lost.projection.retired==1
        @test isempty(index.work.scopes)
        @test isempty(A.propose_roles(worker,A.withdraw_response_roots(worker,index,["2"]),a,[2,5],Dict()).offers)
        new=circshift(a,(0,1))
        translated=only(A.propose_roles(worker,index,new,[2,5],Dict()).offers)
        @test translated.basis===:translated
        @test translated.targets==[(1,0,4,0),(1,2,2,9)]
        uncertain=[fill(UInt8(9),3,1) a a]
        @test isempty(A.propose_roles(worker,index,uncertain,[2,5],Dict()).offers)
        example!(worker,index,a,(5,-1,-1),b)
        @test only(A.propose_roles(worker,index,a,[2,5],Dict()).offers).experiment===:local_repeat
        # Two different answers under an identical observed condition.
        example!(worker,index,a,(5,-1,-1),a)
        @test isempty(A.propose_roles(worker,index,a,[2,5],Dict()).offers)
        @test_throws ErrorException A.role_dependencies(index,offer)
    end
end

with_test_kernel(only(ARGS)) do worker
    @testset "全冲突逐类保留首对反例，撤源后只重开受影响成员" begin
        index=A.ResponseIndex()
        base=UInt8[4 2 0]
        changed=UInt8[7 8 0]
        for a in (1,2), frame in (changed,base)
            example!(worker,index,base,(a,-1,-1),frame)
        end
        plan=A.propose_roles(worker,index,base,[1,2],Dict())
        @test isempty(plan.offers)
        @test only(plan.readings)==(;slot=1,status="blocked",pairs=[(1,2),(3,4)])
        examples=A.role_examples(index,[(0,0,4),(1,0,2)],[(0,0)],4)
        table=A.role_rows([(0,0,4),(1,0,2)],[(0,0)],examples,4)
        @test isnothing(A.fit_role(worker,table.pattern,table.origins,examples,4))
        for fields in ([-3],[-3,1],[-3,1,3],[-3,1,4],[-3,1,5],[-3,1,2,1,2])
            @test_throws ErrorException A.blocked_role_pairs(table,fields)
        end
        restored=A.withdraw_response_roots(worker,index,["2","3"])
        approved=A.propose_roles(worker,restored,base,[1,2],Dict())
        @test only(approved.readings).status=="fitted"
        @test only(approved.offers).command==(1,-1,-1)
        @test isempty(A.propose_roles(worker,index,base,[1,2],Dict()).offers)
    end
end
