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

@testset "原生双管道区分正常结束、派发失败与观察进程失败" begin
    function trial(f,mode="ready")
        mktempdir() do dir
            script=raw"""
            import pathlib, sys
            path = pathlib.Path(sys.argv[1])/"messages"
            with path.open("w") as capture:
                if sys.argv[2] == "unavailable":
                    sys.exit(2)
                print("ready")
                for message in sys.stdin:
                    capture.write(message)
                    if message == "abort\n":
                        sys.exit(1)
                    if message == "end\n":
                        print("closed")
                        sys.exit(0 if sys.argv[2] == "ready" else 3)
                    print("recorded")
                sys.exit(4)
            """
            python=T.configured_host_python("python")
            pipe=open(Cmd([python,"-I","-B","-u","-c",script,dir,mode]),"r+")
            observer=T.PlayObserver(T.RunStore(dir),T.PlayWindow(5),pipe,0,0)
            outcome=try
                T.run_timed_play(f,observer)
            catch err
                err
            end
            @test process_exited(pipe) && !isopen(pipe.in) && !isopen(pipe.out)
            @test isnothing(T.ACTIVE_PLAY[])
            clock=T.read_json(joinpath(dir,"play-clock.json"))
            outcome,clock,readlines(joinpath(dir,"messages")),pipe.exitcode
        end
    end
    function issue()
        @test T.play_admission!()
        T.play_issue!(Dict("kind"=>"action","command_id"=>"test"))
    end
    function pay()
        T.play_confirm!(Dict("kind"=>"action","completion"=>"confirmed","event_id"=>"test"))
    end
    function settle()
        issue()
        pay()
        T.play_ended!((observation=(state="NOT_FINISHED",),frozen=false))
        :settled
    end
    result,clock,lines,exit=trial(settle)
    @test result==:settled && clock["state"]=="closed" && !haskey(clock,"failure")
    @test lines==["issue test","confirm test","end"] && exit==0
    for paid in (false,true)
        failure=ErrorException("dispatch blocked")
        err,clock,lines,exit=trial() do
            issue()
            if paid
                pay()
                @test T.play_admission!()
            end
            throw(failure)
        end
        @test err===failure && exit==1
        @test last(lines)=="abort" && !("end" in lines)
        @test clock["state"]==clock["reason"]=="failed" && clock["failure"]=="dispatch blocked"
        @test clock["issued"]==1 && clock["paid"]==Int(paid) && clock["admissions"]==1+paid
        @test clock["elapsed_ns"]==clock["stop_ns"]-clock["start_ns"]>=0
    end
    err,clock,lines,exit=trial(settle,"unavailable")
    @test err isa ErrorException && occursin("initialize",clock["failure"]) && exit==2
    @test isempty(lines) && isnothing(clock["start_ns"]) && !isnothing(clock["stop_ns"])
    err,clock,lines,exit=trial(settle,"report_error")
    @test err isa ErrorException && clock["failure"]=="Unsettled public observer" && exit==3
    @test clock["state"]=="failed" && clock["reason"]=="solver_stopped" && last(lines)=="end"
end
end
