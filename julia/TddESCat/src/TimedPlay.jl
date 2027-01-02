# A per-game monotonic budget. Only admission to another decision is
# bounded. A paid request may finish settlement after the deadline.
mutable struct PlayWindow
    seconds::Int
    start_ns::Union{Nothing,UInt64}
    start_unix::Union{Nothing,Float64}
    admissions::Int
    last_admitted_ns::UInt64
    stop_ns::Union{Nothing,UInt64}
    reason::Union{Nothing,String}
end
PlayWindow(seconds::Int) = PlayWindow(seconds,nothing,nothing,0,0,nothing,nothing)

function admits_play(window::PlayWindow, now=time_ns())
    isnothing(window.stop_ns) &&
        (isnothing(window.start_ns) || now-window.start_ns < UInt64(window.seconds)*1_000_000_000)
end

function admit_play!(window::PlayWindow, now=time_ns())
    admits_play(window,now) || return false
    window.last_admitted_ns=now
    window.admissions+=1
    return true
end

function start_play!(window::PlayWindow, now=time_ns(), wall=time())
    if isnothing(window.start_ns)
        window.start_ns=now
        window.start_unix=wall
    end
end

# Freeze this before closing a scorecard, waiting for learners or checkpointing.
# None of that work can turn a short run into a full observation window.
function stop_play!(window::PlayWindow, state, frozen, now=time_ns())
    isnothing(window.stop_ns) || error("Duplicate play closure")
    window.reason=frozen ? "quarantined" : state=="WIN" ? "win" :
        isnothing(window.start_ns) ? "no_action" : admits_play(window,now) ? "solver_stopped" : "elapsed"
    window.stop_ns=now
    return window.reason
end

mutable struct PlayObserver
    store::RunStore
    window::PlayWindow
    process::Base.Process
    issued::Int
    paid::Int
end
const ACTIVE_PLAY=Base.ScopedValues.ScopedValue{Union{Nothing,PlayObserver}}(nothing)

function play_admission!()
    current=ACTIVE_PLAY[]
    isnothing(current) || admit_play!(current.window)
end
function play_available()
    current=ACTIVE_PLAY[]
    isnothing(current) || admits_play(current.window)
end

function play_status!(current,state;failure=nothing)
    clock=current.window
    endpoint=isnothing(clock.stop_ns) ? time_ns() : clock.stop_ns
    elapsed=isnothing(clock.start_ns) ? nothing : endpoint-clock.start_ns
    deadline=isnothing(clock.start_ns) ? nothing : clock.start_ns+UInt64(clock.seconds)*1_000_000_000
    row=(;
        version=1,state,seconds=clock.seconds,clock="monotonic",clock.start_ns,clock.start_unix,
        deadline_ns=deadline,clock.admissions,clock.last_admitted_ns,elapsed_ns=elapsed,
        clock.stop_ns,clock.reason,current.issued,current.paid)
    isnothing(failure) || (row=merge(row,(;failure)))
    atomic_json(store_path(current.store,"play-clock.json"),row)
end

function play_ended!(rec)
    current=ACTIVE_PLAY[]
    isnothing(current) && return
    stop_play!(current.window,rec.observation.state,rec.frozen)
    play_status!(current,"settling")
end

function play_exchange!(worker, request, expected)
    println(worker,request)
    flush(worker)
    readline(worker)==expected || error("Missing public method evidence for "*request)
end

function play_issue!(command)
    current=ACTIVE_PLAY[]
    isnothing(current) && return
    if command["kind"]=="action"
        current.issued==current.paid || error("Unpaid prospective command")
        play_exchange!(current.process,"issue "*command["command_id"],"recorded")
        # The first signed ordinary action starts the game budget. Compilation,
        # initial RESET and the observer handshake cannot consume that budget.
        start_play!(current.window)
        current.issued+=1
        play_status!(current,"issued")
    end
end

function play_confirm!(command)
    current=ACTIVE_PLAY[]
    isnothing(current) && return
    if command["kind"] in ("action","reset") && command["completion"]=="confirmed"
        play_exchange!(current.process,"confirm "*command["event_id"],"recorded")
        current.paid+=Int(command["kind"]=="action")
        current.issued==current.paid || error("Unmatched public payment")
        play_status!(current,"settled")
    end
end

function with_timed_play(f,rec,config,root)
    duration=get(config.execution,"play_seconds",nothing)
    isnothing(duration) && return f()
    isnothing(ACTIVE_PLAY[]) && rec.ordinary_sent==0 && !isnothing(rec.before_ref) ||
        error("Timed play requires a new confirmed reset")
    python=configured_host_python("python";root)
    program=joinpath(root,"scripts","v22_prospective.py")
    process=open(Cmd([python,"-I","-B","-u",program,store_path(rec.store),rec.before_ref]),"r+")
    observer=PlayObserver(rec.store,PlayWindow(duration),process,0,0)
    run_timed_play(f,observer)
end

# A failed solver must not request a final report. A process opened with "r+"
# owns two pipes. Close the writer for EOF, without a socket shutdown.
function abort_play_observer!(process)
    if !process_exited(process) && isopen(process.in)
        try
            println(process,"abort")
            flush(process)
        catch error
            # The observer may already have exited between the check and write.
            error isa Base.IOError || rethrow()
        finally
            close(process.in)
        end
    end
    if timedwait(()->process_exited(process),5.0;pollint=0.02)==:timed_out
        kill(process)
        timedwait(()->process_exited(process),2.0;pollint=0.02)==:timed_out && kill(process,Base.SIGKILL)
    end
    wait(process)
    close(process)
end

function run_timed_play(f,observer)
    process=observer.process
    try
        readline(process)=="ready" || error("Public observer failed to initialize")
        play_status!(observer,"ready")
        result=Base.ScopedValues.with(f,ACTIVE_PLAY=>observer)
        isnothing(observer.window.stop_ns) && error("Missing online closure")
        play_exchange!(process,"end","closed")
        wait(process)
        success(process) && observer.issued==observer.paid || error("Unsettled public observer")
        close(process)
        play_status!(observer,"closed")
        return result
    catch failure
        # Keep the original cutoff if online play had already ended. Never
        # count the time spent draining the reviewer as gameplay.
        clock=observer.window
        if isnothing(clock.stop_ns)
            clock.stop_ns=time_ns()
            clock.reason="failed"
        end
        try
            play_status!(observer,"failed";failure=first(sprint(showerror,failure),512))
        catch err
            @warn "Failed to persist play failure" exception=(err,catch_backtrace())
        end
        try
            abort_play_observer!(process)
        catch err
            @warn "Failed to close public observer" exception=(err,catch_backtrace())
        end
        rethrow()
    end
end
