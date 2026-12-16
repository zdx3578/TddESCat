using Test, TddESCat

@testset "原生运行配置只读受管文件或显式路径" begin
    mktempdir() do root
        root=realpath(root)
        frozen=joinpath(root,"capture")
        local_file=joinpath(frozen,"config","runtime.local.toml")
        shared=joinpath(root,".runtime","TddESCat","runtime.local.toml")
        mkpath(dirname(local_file))
        mkpath(dirname(shared))
        write(local_file,"pinned = true")
        write(shared,"host = true")
        withenv("TDDESC_RUNTIME_CONFIG"=>joinpath(root,"missing")) do
            @test TddESCat.runtime_config(frozen)==local_file
            @test TddESCat.runtime_config(frozen,shared)==shared
            rm(local_file)
            @test TddESCat.runtime_config(frozen)==shared
        end
    end
end
