using Test
import TddESCat
const T=TddESCat

@testset "Closing a busy computation returns its exact frozen obligation" begin
    mktempdir() do dir
        ready=joinpath(dir,"reading")
        script="""
import signal,sys,time
from pathlib import Path
if "--identity" in sys.argv:
    print("a"*64)
else:
    signal.signal(signal.SIGTERM,signal.SIG_IGN)
    line=sys.stdin.readline()
    Path(sys.argv[1]).write_text(line)
    time.sleep(90)
"""
        python=joinpath(@__DIR__,"../../.venv/bin/python")
        worker=T.ComputeWorker(`$python -c $script $ready`;shutdown_grace=0.3)
        try
            task=@async T.compute_request!(worker,"snapshot","hold",Dict("read"=>[2,3]))
            @test timedwait(()->isfile(ready),15;pollint=0.02)==:ok
            queued=@async T.compute_request!(worker,"later","hold")
            yield()
            shutdown=@async close(worker)
            @test timedwait(()->istaskdone(shutdown),6;pollint=0.02)==:ok
            fetch(shutdown)
            for (pending,snapshot) in [(task,"snapshot"),(queued,"later")]
                result=fetch(pending)
                @test result.execution_status=="invalidated"
                @test only(result.remaining_work)["snapshot"]==snapshot && isnothing(result.value)
            end
            @test process_exited(worker.process)
            close(worker)
        finally
            process_running(worker.process) && kill(worker.process,Base.SIGKILL)
        end
    end
end
