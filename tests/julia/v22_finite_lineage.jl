module FiniteLineageTests
using Test, TddESCat
include(joinpath(@__DIR__,"..","bench","v22_finite_lineage.jl"))
const F=FiniteLineage
const T=TddESCat
const N=T.NativeActionCategory

example(i,values)=Dict("before"=>"e$(i-1)","event"=>"e$i","at"=>i,"command"=>[1,-1,-1],
                       "decision"=>"d$i","rows"=>values)
function trial(rows,target)
    mktempdir() do dir
        path=joinpath(dir,"inputs.json")
        input=(;schema=1,binding=(;inputs=T.program_digest(rows)),rows,target)
        write(path,T.JSON.json(input))
        F.run(dir)
        result=T.parse_json(read(joinpath(dir,"native.json"),String))
        @test_throws ErrorException F.run(dir)
        result
    end
end

@testset "实收第三读者不见答案，撤回共用端点并逐读者再生" begin
    N.with_backend(N.contract()) do
        whole=[[1,1,1,1],[1,1,2,3],[1,2,1,4],[1,2,2,5],[1,2,3,6]]
        @test_throws ErrorException F.packet(example(1,[[1,1,1,0]]))
        @test_throws ErrorException F.packet(example(1,[whole[1],whole[1]]))
        @test_throws ErrorException F.packet(example(1,[[1,2,16,1]]))
        @test_throws ErrorException trial([example(2,whole),example(1,whole)],2)
        first=trial([example(1,[whole[1]]),example(2,whole)],nothing)
        @test isnothing(first["challenge"]) && isnothing(first["results"][1]["paid"])
        @test first["results"][2]["paid"]==Dict("agreed"=>4,"missed"=>0,"unknown"=>3,"swap"=>[0,0,18])
        @test first["results"][1]["after"]==first["results"][2]["before"]
        chain=trial([example(i,whole) for i in 1:4],4)
        @test chain["results"][4]["paid"]==Dict("agreed"=>4,"missed"=>3,"unknown"=>0,"swap"=>[5,4,0])
        @test all(row["definition"]==chain["results"][1]["definition"] for row in chain["results"])
        challenge=chain["challenge"]
        @test all(challenge[k] for k in ("restored","detached","current_withdrawn"))
        @test length(challenge["cases"])==10
        for row in challenge["cases"]
            if row["test"]=="one"
                @test row["live"] && row["sources"]==["e2","e3"]
                @test row["alternatives"]==ones(Int,5) && isempty(row["lost"])
            else
                @test !row["live"] && row["lost"]==collect(1:5)
                @test "e3" ∉ row["removed"]
            end
        end
    end
end
end
