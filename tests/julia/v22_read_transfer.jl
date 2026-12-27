using Test
include(joinpath(@__DIR__,"..","bench","v22_read_transfer.jl"))
@testset "预先核对完整父子图、顺序、缺项及两个预算" begin
    spec=T.read_json(ARGS[1])
    digest=spec["panel_sha256"]
    spec["panel_sha256"]="foreign"
    @test_throws ErrorException paired_material(spec,ARGS[2])
    spec["panel_sha256"]=digest
    dropped=deepcopy(spec)
    pop!(dropped["tasks"])
    @test_throws ErrorException paired_material(dropped,ARGS[2])
    order=deepcopy(spec)
    reverse!(order["tasks"])
    @test_throws ErrorException paired_material(order,ARGS[2])
    charges=deepcopy(spec)
    issued=first(row for t in charges["tasks"] for row in t["records"] if row["questions"]>0)
    issued["work"]["parent"]["states"]+=1
    @test_throws ErrorException paired_material(charges,ARGS[2])
end
time_transfer(ARGS...)
