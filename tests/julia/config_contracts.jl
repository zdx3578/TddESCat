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
        active = read(joinpath(root,"config/v14_public25.toml"),String)
        cp(joinpath(root,"config/stitch.toml"),joinpath(folder,"stitch.toml"))
        for (value,options,ok) in (("true","max_ordinary_actions=10",true),
                ("1","max_ordinary_actions=10",false),("false","max_ordinary_actions=10",false),
                ("true","",false),("true","max_ordinary_actions=10\nfrozen_evaluation=true",false))
            write(path,replace(active,"[execution]"=>"[execution]\nmeasure_origin_prices=$value\n$options"))
            if ok
                @test load_run_config(path).execution["measure_origin_prices"]===true
            else
                @test_throws ArgumentError load_run_config(path)
            end
        end
        for (sequence,options,ok) in (("9","max_ordinary_actions=10",true),
                ("0","max_ordinary_actions=10",false),("true","max_ordinary_actions=10",false),
                ("9","",false),("9","max_ordinary_actions=10\nfrozen_evaluation=true",false))
            write(path,replace(active,"[execution]"=>"[execution]\nwithdraw_click_sequence=$sequence\n$options"))
            if ok
                @test load_run_config(path).execution["withdraw_click_sequence"]==9
            else
                @test_throws ArgumentError load_run_config(path)
            end
        end
        for (value,options,valid) in (("9","max_ordinary_actions=10",true),("true","max_ordinary_actions=10",false),
                ("0","max_ordinary_actions=10",false),("9","max_ordinary_actions=10\nwithdraw_click_sequence=2",false),
                ("9","",false),("9","max_ordinary_actions=10\nfrozen_evaluation=true",false))
            write(path,replace(active,"[execution]"=>"[execution]\nwithhold_motion_grant_sequence=$value\n$options"))
            if valid
                @test load_run_config(path).execution["withhold_motion_grant_sequence"]==9
            else
                @test_throws ArgumentError load_run_config(path)
            end
        end
        for (value,options,valid) in (("9","max_ordinary_actions=10",true),("true","max_ordinary_actions=10",false),
                ("0","max_ordinary_actions=10",false),("9","max_ordinary_actions=10\nwithdraw_click_sequence=2",false),
                ("9","max_ordinary_actions=10\nwithhold_motion_grant_sequence=2",false),
                ("9","",false),("9","max_ordinary_actions=10\nfrozen_evaluation=true",false))
            write(path,replace(active,"[execution]"=>"[execution]\nwithhold_regulation_sequence=$value\n$options"))
            if valid
                @test load_run_config(path).execution["withhold_regulation_sequence"]==9
            else
                @test_throws ArgumentError load_run_config(path)
            end
        end
        for (value,options,valid) in (("9","max_ordinary_actions=10",true),("true","max_ordinary_actions=10",false),
                ("0","max_ordinary_actions=10",false),("9","max_ordinary_actions=10\nwithdraw_click_sequence=2",false),
                ("9","max_ordinary_actions=10\nwithhold_motion_grant_sequence=2",false),
                ("9","max_ordinary_actions=10\nwithhold_regulation_sequence=2",false),
                ("9","",false),("9","max_ordinary_actions=10\nfrozen_evaluation=true",false))
            write(path,replace(active,"[execution]"=>"[execution]\nwithhold_motion_priority_sequence=$value\n$options"))
            if valid
                @test load_run_config(path).execution["withhold_motion_priority_sequence"]==9
            else
                @test_throws ArgumentError load_run_config(path)
            end
        end
        selector="9/"*repeat("a",64)
        for (value,additional,valid) in ((selector,"max_ordinary_actions=10",true),
                (selector,"",false),(selector,"max_ordinary_actions=10\nwithdraw_click_sequence=9",false),
                (selector,"max_ordinary_actions=10\nfrozen_evaluation=true",false),
                ("9/motion-both","max_ordinary_actions=10",true),
                ("9/motion-selected","max_ordinary_actions=10",true),
                ("9/motion-alternate","max_ordinary_actions=10",true),
                ("9/motion","max_ordinary_actions=10",false),
                ("9/motion-selected","",false),
                ("9/motion-both","max_ordinary_actions=10\nwithhold_motion_priority_sequence=5",false),
                ("9/abc","max_ordinary_actions=10",false))
            write(path,replace(active,"[execution]"=>"[execution]\nwithdraw_scoped_use=\"$value\"\n$additional"))
            if valid
                @test load_run_config(path).execution["withdraw_scoped_use"]==value
            else
                @test_throws ArgumentError load_run_config(path)
            end
        end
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
        settings = "\n[introspection]\nresident_workers=1\nmax_workers=2\nreview_seconds=30\nmax_gap_seconds=8\ncatchup_seconds=60\n"
        write(path, base * settings)
        @test load_run_config(path).run_name == load_run_config(joinpath(root, "config/bench_agent.toml")).run_name
        for change in ("resident_workers=1"=>"resident_workers=3", "review_seconds=30"=>"review_seconds=true",
                       "max_gap_seconds=8"=>"max_gap_seconds=0", "max_workers=2"=>"max_workers=1.0",
                       "catchup_seconds=60"=>"extra=1", "catchup_seconds=60"=>"catchup_seconds=60\nextra=1")
            write(path, base * replace(settings,change))
            @test_throws ArgumentError load_run_config(path)
        end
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
