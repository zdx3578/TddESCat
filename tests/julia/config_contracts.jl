using Test
using TddESCat

root = normpath(joinpath(@__DIR__, "../.."))
@testset "Run configuration" begin
    native = load_run_config(joinpath(root, "config/v14_public25.toml"))
    @test native.execution["memory_enforcement"] == "native_process"
    @test !haskey(native.execution, "solver_heap_hint_bytes")
    cfg = load_run_config(joinpath(root, "config/real_public.toml"))
    @test cfg.run_root == joinpath(TddESCat.runtime_home(root), "runs")
    @test cfg.environment["credentials_file"] == joinpath(root, "config/secrets.local.toml")
    @test cfg.learning["engine"] == joinpath(root, "target/release/tddesc-stitch")
    @test !haskey(load_run_config(joinpath(root, "config/bench_agent.toml")).environment, "credentials_file")
    mktempdir() do folder
        path = joinpath(folder, "agent.toml")
        base = read(joinpath(root, "config/bench_agent.toml"), String)
        for hint in (0, 1342177280)
            write(path,replace(base,"[execution]"=>"[execution]\nsolver_heap_hint_bytes = $hint"))
            if hint==0
                @test_throws ArgumentError load_run_config(path)
            else
                @test load_run_config(path).execution["solver_heap_hint_bytes"]==hint
            end
        end
        for (before, after) in (("schema_version = 2", "schema_version = 1"),
                ("memory_enforcement = \"cooperative\"", "memory_enforcement = \"cgroup_v2\""),
                ("post_retry = false", "post_retry = true"),
                ("redirect = false", "redirect = 0"),
                ("max_public_commands = 2", "max_public_commands = true"),
                ("max_public_commands = 2", "max_public_commands = 2\nmax_ordinary_actions = false"),
                ("max_public_commands = 2", "max_public_commands = 2\nmax_ordinary_actions = 0"),
                ("game_selection = \"public_list\"", "game_selection = \"explicit\""))
            write(path, replace(base, before => after))
            @test_throws ArgumentError load_run_config(path)
        end
        write(path,replace(base,"[execution]"=>"[execution]\njulia_trace_compile = 1"))
        @test_throws ArgumentError load_run_config(path)
        write(path,replace(base,"[execution]"=>"[execution]\njulia_trace_compile = true"))
        @test load_run_config(path).execution["julia_trace_compile"] === true
        for level in ("-1","4","true","0.0")
            write(path,replace(base,"[execution]"=>"[execution]\njulia_opt_level = $level"))
            @test_throws ArgumentError load_run_config(path)
        end
        write(path, base * "\nunknown_field = 1\n")
        @test_throws ArgumentError load_run_config(path)
    end
    @test TddESCat.circuit_change_process(cfg)===nothing
    mktempdir() do folder
        data=TddESCat.TOML.parsefile(cfg.path)
        data["learning"]["policy_file"]=cfg.learning["policy_file"]
        policy=get!(data["learning"],"circuit_policy",Dict{String,Any}())
        process=Dict{String,Any}("kind"=>"reset_prospective_structure_scores","probability"=>0.25)
        policy["change_process"]=process
        path=joinpath(folder,"agent.toml")
        save()=open(io->TddESCat.TOML.print(io,data),path,"w")
        for rate in (0,0.25,1)
            process["probability"]=rate
            save()
            @test TddESCat.circuit_change_process(load_run_config(path))==process
        end
        for rate in (-0.05,1.1,true,Inf,"automatic")
            process["probability"]=rate
            save()
            @test_throws ArgumentError load_run_config(path)
        end
        process["probability"]=0.25
        process["kind"]="unspecified_change"
        save()
        @test_throws ArgumentError load_run_config(path)
    end
end
