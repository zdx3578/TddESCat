module ReconstructedImages
using Test,TddESCat
const T=TddESCat
const M=T.MotionRevisions
const N=T.NativeActionCategory
const D=T.GeneratedReads
const c=(1,-1,-1)
function frame(t)
    a=zeros(UInt8,14,16)
    a[5:6,t+2:t+3].=iseven(t) ? [1 2] : [2 1]
    a[1,1:div(2t,3)].=3
    a
end

N.with_backend(N.contract()) do
    @testset "移除专用发现与计时后在新前缀生成候选，移除后代再次停答" begin
        d=D.History()
        D.begin!(d,"start",frame(0))
        issue(invalid=String[];kwargs...)=M.reconstructed_image(d,c,invalid;kwargs...)
        @test issue().state=="no_consumer"
        for n in 1:5
            D.advance!(d,T.AdjacentEffects.action_frame_diff(string(n),d.before,c,d.frame,[frame(n)]))
        end
        @test issue(;method=false).state=="removed"
        @test !haskey(d.motion,M.PROBE_LANGUAGE)
        @test issue(;budget=0).state=="pending"
        @test isnothing(issue(;budget=0).image)
        order=issue()
        @test !order.authority && order.state=="evaluated"
        @test collect(keys(d.motion))==[M.PROBE_LANGUAGE]
        @test order.image.binding=="e5972ba447a15e70b1aba960f1c9dd53016724e23b67fab41e29f49740a3f46c"
        @test only(M.image_diagnosis(order.image,frame(5),frame(6)).paths).matches.complete
        @test !only(M.image_diagnosis(order.image,frame(5),frame(4)).paths).matches.complete
        @test issue().image==order.image
        @test isnothing(issue([M.PROBE_LANGUAGE]).image)
        @test isnothing(issue(;clock=false).image)
        @test isnothing(issue([order.image.id]).image)
        @test isnothing(issue(["4"]).image)
        @test only(only(order.models).predictions).composition.external.mode=="rebuilt"
        @test isempty(only(d.motion[M.PROBE_LANGUAGE].models).pieces)
        @test all(row->isnothing(row.parts),only(d.motion[M.PROBE_LANGUAGE].models).rows)
        empty!(d.motion)
        @test issue()==order
        ordinary=M.plan(d,[c],Dict(),String[])
        @test length(d.motion)==2
        @test issue()==order
        @test ordinary.control===false
        D.begin!(d,"other",frame(5))
        @test isempty(d.motion) && issue().state=="no_consumer"
        @test_throws ArgumentError issue(;budget=-1)
        @test_throws ArgumentError M.reconstructed_image(d,(7,-1,-1),String[])
    end
end
end
