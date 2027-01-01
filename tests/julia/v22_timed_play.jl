module TimedPlayTests
using TddESCat, Test
const T = TddESCat

@testset "计时从首笔普通命令开始，重置不延长预算" begin
    clock=T.PlayWindow(86400)
    @test T.admits_play(clock, UInt64(999999999999999))
    @test T.admit_play!(clock, UInt64(5))
    T.start_play!(clock, UInt64(80), 3.0)
    edge=UInt64(80 + 86400*10^9)
    @test T.admit_play!(clock,edge-1)
    T.start_play!(clock,edge-2, 91.0)
    @test clock.start_ns==80 && clock.start_unix==3
    @test !T.admit_play!(clock,edge)
    @test !T.admits_play(clock,edge+1)
    @test clock.last_admitted_ns==edge-1 && clock.admissions==2
    @test T.stop_play!(clock,"NOT_FINISHED",false,edge)=="elapsed"
    @test_throws ErrorException T.stop_play!(clock,"WIN",false,edge)
    @test T.stop_play!(T.PlayWindow(6),"GAME_OVER",false)=="no_action"
    for (state,frozen,reason) in (("WIN",false,"win"),("GAME_OVER",false,"solver_stopped"),
                                  ("NOT_FINISHED",true,"quarantined"))
        early=T.PlayWindow(9)
        T.start_play!(early,UInt64(20),2.0)
        @test T.stop_play!(early,state,frozen,UInt64(400))==reason
        @test !T.admit_play!(early,UInt64(420))
        @test early.stop_ns==400
    end
    @test T.play_available() && T.play_admission!()
    @test T.play_issue!(nothing)===nothing
    @test T.play_confirm!(nothing)===nothing
end

@testset "完整冷启动的计时设置不改变对照与步数配置" begin
    path=joinpath(@__DIR__,"../../config/v21_common_public25.toml")
    cfg=T.load_run_config(path)
    @test T.with_timed_play(()->:unchanged,nothing,cfg,nothing)==:unchanged
    source=read(path,String)
    # The projection into each case receives absolute executable paths.
    source=replace(source,"../target/"=>abspath(joinpath(dirname(path),"../target"))*"/",
        "\"stitch.toml\""=>"\""*abspath(joinpath(dirname(path),"stitch.toml"))*"\"")
    mktempdir() do tmp
        name=joinpath(tmp,"agent.toml")
        function parsed(extra)
            write(name,replace(source,"[execution]"=>"[execution]\n"*extra))
            T.load_run_config(name)
        end
        test=parsed("play_seconds = 86400")
        @test test.execution["play_seconds"]==86400 && T.configured_search_mode(test)==:full
        for invalid in ("0","true","-1","86400.0","1\nmax_ordinary_actions=50")
            @test_throws ArgumentError parsed("play_seconds = "*invalid)
        end
    end
end
end
