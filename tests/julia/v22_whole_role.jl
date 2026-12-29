module WholeRoleTest
using Test
include("../bench/v22_whole_role.jl")
const W=WholeRoles

function panel(u,stable=true)
    before=[0;fill(9,u);fill(3,4-u);9;9;5]
    arms=Any[]
    for j in 0:1
        after=copy(before)
        if j==0 || stable
            after[u+1]=3
        end
        after[end]=5+j
        push!(arms,Dict{String,Any}("command"=>[6,j,0],"frames"=>[[after]]))
    end
    Dict{String,Any}("frame"=>[before],"arms"=>arms)
end

@testset "同一组干预的公共编辑先变成带删除证明的条件" begin
    W.S.N.with_backend(W.S.N.contract()) do
        raw=W.P.observations([panel(3),panel(2)])
        rules=W.shared(raw)
        proof=only(rules).proof
        @test proof.status=="narrowed"
        @test proof.ports[only(proof.keys)]==[(1,0)]
        @test length(only(proof.deletions))==1
        frame=W.T.matrix_frame(panel(1)["frame"])
        @test W.project(rules,frame).edits==[(1,0,9,3)]
        @test isempty(W.shared(raw[1:1]))
        @test isempty(W.shared(W.P.observations([panel(3),panel(2,false)])))
        @test_throws ErrorException W.shared([raw;raw])
        common=(;edits=[(1,0,9,3)],missing=W.Point[])
        candidate=(;members=[(2,0),(3,0)],after=[1,1])
        @test W.combine(frame,common,[candidate]).edits==[(1,0,9,3),(2,0,3,1),(3,0,3,1)]
        conflict=(;members=[(1,0)],after=[2])
        @test isnothing(W.combine(frame,common,[candidate,conflict]).edits)
        rows=[(;event="x",panel=1,origin=(1,0),output=[7]),(;event="y",panel=2,origin=(1,0),output=[3])]
        frames=[[1 9 2],[4 9 5]]
        shape=[(0,0,9)]
        full=W.S.resolve(shape,rows,frames)
        @test full.keys==[[1],[2]]
        statuses=Set{String}()
        for a in [1,4,6],b in [2,5,6]
            current=[a 9 b]
            focused=W.S.resolve(shape,rows,frames;demand=(current,[(1,0)]))
            prior=W.S.apply(full,current,(1,0))
            fresh=W.S.apply(focused,current,(1,0))
            push!(statuses,fresh.status)
            @test (prior.after,prior.support,prior.status)==(fresh.after,fresh.support,fresh.status)
            @test length(only(focused.applications).rejected)+length(fresh.support)==length(rows)
            @test_throws ErrorException W.S.apply(focused,[0 9 b],(1,0))
            @test_throws ErrorException W.S.apply(focused,current,(1,0);exclude=[1])
        end
        @test statuses==Set(["accepted","disagreement","unbound"])
        labels=Dict((6,i,0)=>i<5 ? "change" : i<12 ? "hold" : "uncertain" for i in 0:14)
        sampled=W.sample(labels)
        @test length(sampled.study)==6 && length(sampled.held)==4
        @test isdisjoint(sampled.study,sampled.held)
        @test all(c->labels[c]!="uncertain",[sampled.study;sampled.held])
        @test sampled==W.sample(Dict(reverse!(collect(labels))))
    end
end
end
