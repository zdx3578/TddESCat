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
