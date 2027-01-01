struct RunConfig
    path::String
    run_name::String
    run_root::String
    environment::Dict{String,Any}
    execution::Dict{String,Any}
    learning::Union{Nothing,Dict{String,Any}}
    search::Union{Nothing,Dict{String,Any}}
    planning::Union{Nothing,Dict{String,Any}}
    compute::Union{Nothing,Dict{String,Any}}
end

strict_integer(value) = value isa Integer && !(value isa Bool)
positive_integer(value) = strict_integer(value) && 0 < value <= typemax(Int)
seconds(value) = value isa Real && !(value isa Bool) && isfinite(value) && value > 0
nonempty_string(value) = value isa String && !isempty(value)
valid_id(value) = nonempty_string(value) && occursin(r"^[A-Za-z0-9][A-Za-z0-9_.-]*\z", value)
valid_probability(value) = value isa Real && !(value isa Bool) && isfinite(value) && 0<=value<=1

function circuit_change_process(config::RunConfig)
    isnothing(config.learning) && return nothing
    policy=get(config.learning,"circuit_policy",nothing)
    return isnothing(policy) ? nothing : get(policy,"change_process",nothing)
end

function require_keys(table, required; optional=(), at="config")
    table isa AbstractDict || throw(ArgumentError("$at must be an object"))
    for key in required
        haskey(table, key) || throw(ArgumentError("Missing $at.$key"))
    end
    for key in keys(table)
        key in required || key in optional || throw(ArgumentError("Unknown $at.$key"))
    end
    return table
end

function check_values(table, fields, valid, at)
    for key in fields
        valid(table[key]) || throw(ArgumentError("Invalid $at.$key"))
    end
end

function config_path(root, value)
    nonempty_string(value) || throw(ArgumentError("Invalid configuration path"))
    return normpath(joinpath(root, value))
end

function runtime_home(root)
    root = realpath(root)
    git = Sys.which("git")
    if !isnothing(git) && ispath(joinpath(root,".git"))
        cmd = Cmd([git,"-C",root,"rev-parse","--path-format=absolute","--git-common-dir"])
        common = strip(read(pipeline(ignorestatus(cmd);stderr=devnull),String))
        isempty(common) || (root=dirname(realpath(common)))
    end
    return joinpath(dirname(root),".runtime","TddESCat")
end

function runtime_config(root,path=nothing)
    isnothing(path) || return abspath(path)
    root=realpath(root)
    local_path = joinpath(root,"config","runtime.local.toml")
    !ispath(joinpath(root,".git")) && isfile(local_path) && return local_path
    shared = joinpath(runtime_home(root),"runtime.local.toml")
    return ispath(shared) || !ispath(local_path) ? shared : local_path
end

function native_python_path(path)
    path isa String && isabspath(path) && isfile(path) && (filemode(path) & 0o111 != 0) ||
        throw(ArgumentError("Expected an absolute executable host Python: $path"))
    seen = Set{String}()
    candidate = path
    while true
        candidate in seen && throw(ArgumentError("Cyclic Python executable link: $path"))
        push!(seen,candidate)
        for parent in (dirname(candidate),realpath(dirname(candidate)))
            while true
                (basename(parent) in (".venv","venv") || isfile(joinpath(parent,"pyvenv.cfg")) ||
                    isfile(joinpath(parent,"conda-meta","history"))) &&
                    throw(ArgumentError("A native host Python is required: $path"))
                parent == dirname(parent) && break
                parent = dirname(parent)
            end
        end
        islink(candidate) || return path
        candidate = normpath(joinpath(dirname(candidate),readlink(candidate)))
    end
end

function configured_host_python(role="compute_python", supplied=nothing; root=normpath(joinpath(@__DIR__,"../../..")))
    role in ("python","compute_python") || throw(ArgumentError("Unknown Python role: $role"))
    runtime = TOML.parsefile(runtime_config(root))
    version = TOML.parsefile(joinpath(root,"config","toolchains.toml"))["python"]["version"]
    runtime[role]["version"] == version || throw(ArgumentError("Native Python version differs from lock"))
    configured = native_python_path(runtime[role]["executable"])
    path = isnothing(supplied) || supplied == "@compute_python" ? configured : native_python_path(supplied)
    realpath(path) == realpath(configured) || throw(ArgumentError("Compute Python differs from configured $role: $path"))
    probe = "import sys; print(sys.executable); print(sys.prefix); print(sys.base_prefix); print('.'.join(map(str,sys.version_info[:3])))"
    fields = split(chomp(read(Cmd([configured,"-I","-c",probe]),String)),'\n')
    length(fields) == 4 && realpath(fields[1]) == realpath(configured) && fields[2] == fields[3] && fields[4] == version ||
        throw(ArgumentError("Native Python identity mismatch: $configured"))
    return configured
end

function stitch_policy(text)
    policy = require_keys(TOML.parse(text), ("schema_version", "language", "search", "max_arity",
        "sym_var_cost", "search_options", "processing", "termination", "progress"); at="stitch")
    policy["schema_version"] === 2 && policy["language"] == "typed-op-children-db-v1" &&
        policy["search"] == "best-first" && policy["sym_var_cost"] === 1 &&
        strict_integer(policy["max_arity"]) && 0 <= policy["max_arity"] ||
        throw(ArgumentError("Unsupported E-Stitch policy"))
    termination = require_keys(policy["termination"], ("learning",); at="stitch.termination")
    termination["learning"] == "verified_compression_fixed_point" ||
        throw(ArgumentError("Unsupported learning termination"))
    return policy
end

function load_run_config(path::AbstractString)
    path = abspath(path)
    data = require_keys(TOML.parsefile(path), ("schema_version", "run_name", "run_root",
        "environment", "execution"); optional=("learning", "search", "planning", "compute", "codex_feedback", "introspection"))
    if haskey(data,"introspection")
        fields=("resident_workers","max_workers","review_seconds","max_gap_seconds","catchup_seconds")
        review=require_keys(data["introspection"], fields; at="introspection")
        check_values(review,fields,positive_integer,"introspection")
        review["resident_workers"] <= review["max_workers"] ||
            throw(ArgumentError("introspection.resident_workers exceeds max_workers"))
    end
    if haskey(data,"codex_feedback")
        feedback=require_keys(data["codex_feedback"],("audit_dir","consumer");at="codex_feedback")
        check_values(feedback,("audit_dir","consumer"),nonempty_string,"codex_feedback")
    end
    strict_integer(data["schema_version"]) && data["schema_version"] == 2 ||
        throw(ArgumentError("Unsupported run config version"))
    valid_id(data["run_name"]) || throw(ArgumentError("Invalid run_name"))
    dir = dirname(path)
    env = require_keys(data["environment"], ("base_url", "competition_mode", "game_selection",
        "connect_timeout_seconds", "request_timeout_seconds");
        optional=("credentials_file", "game_id"), at="environment")
    url = env["base_url"]
    nonempty_string(url) && occursin(r"^https?://(?:\[[A-Fa-f0-9:]+\]|[A-Za-z0-9.-]+)(?::[0-9]+)?/?\z", url) ||
        throw(ArgumentError("Invalid environment.base_url"))
    env["base_url"] = rstrip(url, '/')
    check_values(env, ("competition_mode",), x -> x isa Bool, "environment")
    check_values(env, ("connect_timeout_seconds", "request_timeout_seconds"), seconds, "environment")
    selection = env["game_selection"]
    (selection == "public_list" && !haskey(env, "game_id") ||
        selection == "explicit" && valid_id(get(env, "game_id", nothing))) ||
        throw(ArgumentError("Invalid environment game selection"))
    if haskey(env, "credentials_file")
        env["credentials_file"] = config_path(dir, env["credentials_file"])
    end

    exec = require_keys(data["execution"], ("max_public_commands", "one_inflight_per_guid",
        "post_retry", "redirect", "memory_enforcement");
        optional=("solver_memory_bytes", "learning_memory_bytes", "solver_heap_hint_bytes", "julia_opt_level", "julia_trace_compile", "measure_origin_prices", "withdraw_click_sequence", "withdraw_scoped_use", "withhold_motion_grant_sequence", "withhold_regulation_sequence", "withhold_motion_priority_sequence",
            "v22_transfer_file","v22_transfer_sha256","reverse_experiment","unified_search_mode","play_seconds","frozen_evaluation", "max_ordinary_actions","compute_shutdown_grace_seconds","required_cognition_seconds"), at="execution")
    if haskey(exec,"play_seconds")
        n=exec["play_seconds"]
        positive_integer(n) && n <= typemax(Int) ÷ 1_000_000_000 &&
            selection=="explicit" && !env["competition_mode"] &&
            startswith(env["base_url"],"http://127.0.0.1:") &&
            exec["max_public_commands"]=="unlimited" && !haskey(exec,"max_ordinary_actions") &&
            get(exec,"unified_search_mode","full")=="full" && exec["memory_enforcement"]=="native_process" &&
            haskey(data,"learning") && get(get(data,"planning",Dict()),"autonomous",false)===true &&
            !get(exec,"frozen_evaluation",false) && !haskey(data["learning"],"prior_evidence") ||
            throw(ArgumentError("Timed play requires a cold autonomous public run"))
    end
    if haskey(exec,"reverse_experiment")
        get(exec,"unified_search_mode",nothing)=="full" ||
            throw(ArgumentError("Directed experiments require a bounded active search"))
        ReverseExperiments.configuration(exec["reverse_experiment"])
    end
    if haskey(exec,"unified_search_mode")
        haskey(exec,"max_ordinary_actions") && selection=="explicit" && !env["competition_mode"] &&
            !get(exec,"frozen_evaluation",false) && haskey(data,"learning") ||
            throw(ArgumentError("Search controls require a bounded active run"))
        checked_search_mode(exec["unified_search_mode"])
    end
    if haskey(exec,"v22_transfer_file") || haskey(exec,"v22_transfer_sha256")
        prior_file=get(exec,"v22_transfer_file",nothing)
        seal=get(exec,"v22_transfer_sha256",nothing)
        nonempty_string(prior_file) && isabspath(prior_file) && nonempty_string(seal) &&
            occursin(r"^[0-9a-f]{64}\z",seal) && !get(exec,"frozen_evaluation",false) &&
            haskey(exec,"max_ordinary_actions") && selection=="explicit" &&
            !env["competition_mode"] && haskey(data,"learning") && !haskey(data["learning"],"prior_evidence") ||
            throw(ArgumentError("Expected a bounded live transfer target with a sealed source"))
    end
    seconds(get(exec,"compute_shutdown_grace_seconds",2)) || throw(ArgumentError("Invalid compute shutdown grace"))
    haskey(exec,"required_cognition_seconds") && !seconds(exec["required_cognition_seconds"]) &&
        throw(ArgumentError("Invalid required cognition deadline"))
    check_values(exec, ("max_public_commands",),
        value -> value == "unlimited" || positive_integer(value), "execution")
    exec["one_inflight_per_guid"] === true && exec["post_retry"] === false &&
        exec["redirect"] === false || throw(ArgumentError("Invalid retry or inflight policy"))
    get(exec,"julia_trace_compile",false) isa Bool || throw(ArgumentError("Invalid execution.julia_trace_compile"))
    if haskey(exec,"julia_opt_level")
        level=exec["julia_opt_level"]
        level isa Int && 0<=level<=3 || throw(ArgumentError("Invalid execution.julia_opt_level"))
    end
    enforcement = exec["memory_enforcement"]
    get(exec, "frozen_evaluation", false) isa Bool || throw(ArgumentError("Invalid execution.frozen_evaluation"))
    enforcement in ("native_process", "cooperative") || throw(ArgumentError("Invalid memory_enforcement"))
    for field in ("max_ordinary_actions", "solver_memory_bytes", "learning_memory_bytes", "solver_heap_hint_bytes")
        if haskey(exec, field)
            positive_integer(get(exec, field, nothing)) || throw(ArgumentError("Invalid execution.$field"))
        end
    end

    if haskey(exec,"measure_origin_prices")
        exec["measure_origin_prices"]===true && haskey(exec,"max_ordinary_actions") &&
            !get(exec,"frozen_evaluation",false) && haskey(data,"learning") ||
            throw(ArgumentError("Origin cost comparison requires an active bounded session"))
    end
    if haskey(exec,"withhold_motion_priority_sequence")
        sequence=exec["withhold_motion_priority_sequence"]
        sequence isa Int && sequence>0 && haskey(exec,"max_ordinary_actions") &&
            !any(k->haskey(exec,k),("withdraw_click_sequence","withdraw_scoped_use",
                "withhold_motion_grant_sequence","withhold_regulation_sequence")) &&
            !get(exec,"frozen_evaluation",false) && haskey(data,"learning") ||
            throw(ArgumentError("Motion priority exclusion requires one bounded active diagnostic"))
    end
    if haskey(exec,"withhold_regulation_sequence")
        sequence=exec["withhold_regulation_sequence"]
        sequence isa Int && sequence>0 && haskey(exec,"max_ordinary_actions") &&
            !any(k->haskey(exec,k),("withdraw_click_sequence","withdraw_scoped_use","withhold_motion_grant_sequence")) &&
            !get(exec,"frozen_evaluation",false) && haskey(data,"learning") ||
            throw(ArgumentError("Regulation exclusion requires one bounded active diagnostic"))
    end
    if haskey(exec,"withhold_motion_grant_sequence")
        sequence=exec["withhold_motion_grant_sequence"]
        sequence isa Int && sequence>0 && haskey(exec,"max_ordinary_actions") &&
            !haskey(exec,"withdraw_click_sequence") && !haskey(exec,"withdraw_scoped_use") &&
            !get(exec,"frozen_evaluation",false) && haskey(data,"learning") ||
            throw(ArgumentError("Motion grant exclusion requires one bounded active diagnostic"))
    end
    if haskey(exec,"withdraw_scoped_use")
        scoped_withdrawal(exec["withdraw_scoped_use"])
        haskey(exec,"max_ordinary_actions") && !haskey(exec,"withdraw_click_sequence") &&
            !get(exec,"frozen_evaluation",false) && haskey(data,"learning") ||
            throw(ArgumentError("Scoped withdrawal needs one bounded active diagnostic"))
    end
    if haskey(exec,"withdraw_click_sequence")
        sequence=exec["withdraw_click_sequence"]
        sequence isa Int && sequence>0 && haskey(exec,"max_ordinary_actions") &&
            !get(exec,"frozen_evaluation",false) && haskey(data,"learning") ||
            throw(ArgumentError("Click withdrawal needs a positive command sequence and bounded active learning"))
    end

    learning = get(data, "learning", nothing)
    if !isnothing(learning)
        require_keys(learning, ("engine", "policy_file", "batch_confirmed_events");
            optional=("unified_cognition_version","prior_evidence","association","relation_guards","sequences","background_search","prior_relation_policies_only",
                "competing_role_backend","circuit_policy"), at="learning")
        get!(learning,"unified_cognition_version",1) === 1 ||
            throw(ArgumentError("Unsupported learning.unified_cognition_version"))
        if haskey(learning,"circuit_policy")
            policy = require_keys(learning["circuit_policy"],();
                optional=("steps","structure_work","threads","seed","rate","checkpoint_steps","change_process"),at="learning.circuit_policy")
            all(k->positive_integer(get(policy,k,1)),("steps","structure_work","threads","checkpoint_steps")) &&
                strict_integer(get(policy,"seed",0)) && get(policy,"seed",0)>=0 &&
                seconds(get(policy,"rate",1.0)) ||
                throw(ArgumentError("Invalid learning.circuit_policy"))
            if haskey(policy,"change_process")
                change=require_keys(policy["change_process"],("kind","probability");at="learning.circuit_policy.change_process")
                change["kind"]=="reset_prospective_structure_scores" && valid_probability(change["probability"]) ||
                    throw(ArgumentError("Invalid learning.circuit_policy.change_process"))
            end
        end
        all(get(learning,key,false) isa Bool for key in ("association","relation_guards","sequences","background_search")) ||
            throw(ArgumentError("Invalid association, relation guard, sequence, or background learning option"))
        only_policies=get(learning,"prior_relation_policies_only",false)
        only_policies isa Bool || throw(ArgumentError("Invalid learning.prior_relation_policies_only"))
        if only_policies
            get(exec,"frozen_evaluation",false) && get(learning,"association",false) &&
                !get(learning,"sequences",false) && !get(learning,"background_search",false) ||
                throw(ArgumentError("Policy-only transfer requires frozen association without sequence or background learning"))
        end
        check_values(learning, ("batch_confirmed_events",), positive_integer, "learning")
        learning["engine"] = config_path(dir, learning["engine"])
        learning["policy_file"] = config_path(dir, learning["policy_file"])
        stitch_policy(read(learning["policy_file"], String))
        haskey(learning,"prior_evidence") && (learning["prior_evidence"] = config_path(dir, learning["prior_evidence"]))
    end
    if get(exec,"frozen_evaluation",false)
        !isnothing(learning) && haskey(learning,"prior_evidence") || throw(ArgumentError("Frozen evaluation needs prior evidence"))
    end

    search = get(data, "search", nothing)
    if !isnothing(search)
        require_keys(search, ("context_radii", "allow_full_frame_context", "history_lengths",
            "max_action_coordinates"); optional=("synthesis_work_per_receipt","guard_work_per_receipt"), at="search")
        positive_integer(get(search,"guard_work_per_receipt",1)) ||
            throw(ArgumentError("Invalid search.guard_work_per_receipt"))
        positive_integer(get(search,"synthesis_work_per_receipt",8)) ||
            throw(ArgumentError("Invalid search.synthesis_work_per_receipt"))
        check_values(search, ("max_action_coordinates",), positive_integer, "search")
        check_values(search, ("allow_full_frame_context",), x -> x isa Bool, "search")
        for (key, lower) in (("context_radii", 1), ("history_lengths", 0))
            values = search[key]
            values isa AbstractVector && !isempty(values) && all(x -> strict_integer(x) && x >= lower, values) &&
                sort(unique(values)) == values || throw(ArgumentError("Invalid search.$key"))
        end
    end
    planning = get(data,"planning",nothing)
    if !isnothing(planning)
        isnothing(learning) && throw(ArgumentError("Planning requires learned mechanisms"))
        require_keys(planning,();optional=("goal","autonomous","relation_goals"),at="planning")
        get(planning,"relation_goals",false) isa Bool || throw(ArgumentError("Invalid planning.relation_goals"))
        autonomous = get(planning,"autonomous",false)
        autonomous isa Bool || throw(ArgumentError("Invalid planning.autonomous"))
        if autonomous
            !haskey(planning,"goal") && !haskey(learning,"prior_evidence") ||
                throw(ArgumentError("Autonomous planning requires a cold start without a configured goal"))
        end
        if haskey(planning,"goal")
            goal = require_keys(planning["goal"],("role_color","marker_color");
                optional=("cue_color","marker_gap"),at="planning.goal")
            colors = [key for key in keys(goal) if key != "marker_gap"]
            check_values(goal,colors,n -> strict_integer(n) && 0 <= n <= 15,"planning.goal")
            allunique(goal[key] for key in colors) || throw(ArgumentError("Goal colors coincide"))
            gap = get(goal,"marker_gap",0)
            strict_integer(gap) && 0 <= gap <= 3 || throw(ArgumentError("Invalid planning.goal.marker_gap"))
        end
    end
    compute = get(data,"compute",nothing)
    if !isnothing(compute)
        isnothing(learning) && throw(ArgumentError("Compute backends require a learning session"))
        require_keys(compute,();optional=("factor_kernel","solver_python","circuit_python"),at="compute")
        isempty(compute) && throw(ArgumentError("No compute backend configured"))
        interpreters = Dict{String,String}()
        for field in keys(compute)
            if endswith(field,"_python")
                compute[field] = get!(interpreters,compute[field]) do
                    configured_host_python("compute_python",compute[field])
                end
            else
                compute[field] = config_path(dir,compute[field])
            end
        end
    end
    if !isnothing(learning)
        role_backend = get(learning,"competing_role_backend","native")
        role_backend in ("native","factor") || throw(ArgumentError("Invalid learning.competing_role_backend"))
        if role_backend == "factor" && (isnothing(compute) || !haskey(compute,"factor_kernel"))
            throw(ArgumentError("Factor role queries require compute.factor_kernel"))
        end
    end
    root = normpath(joinpath(@__DIR__,"../../.."))
    run_root = config_path(dir,data["run_root"])
    if !isabspath(data["run_root"]) && normpath(run_root)==joinpath(root,"runs")
        run_root=joinpath(runtime_home(root),"runs")
    end
    return RunConfig(path,data["run_name"],run_root,env,exec,learning,search,planning,compute)
end

function read_api_key(env)
    path = get(env, "credentials_file", nothing)
    isnothing(path) && return nothing
    isfile(path) || throw(ArgumentError("Missing credentials file"))
    (filemode(path) & 0o077) == 0 || throw(ArgumentError("Credentials file must be private"))
    secret = require_keys(TOML.parsefile(path), ("api_key",); at="credentials")["api_key"]
    nonempty_string(secret) && !occursin(r"[[:cntrl:]]", secret) ||
        throw(ArgumentError("Invalid API key"))
    return secret
end

function motion_guard_limits(config::RunConfig)
    search = config.search
    isnothing(search) && return (;)
    return (; context_radii=Tuple(search["context_radii"]), history_lengths=Tuple(search["history_lengths"]),
        allow_full_frame=search["allow_full_frame_context"])
end

function mechanism_limits(config)
    learning = something(config.learning,Dict())
    association = get(learning,"association",false)
    relation_guards = get(learning,"relation_guards",false)
    return merge(motion_guard_limits(config),(;association,relation_guards,
        guard_work=get(something(config.search,Dict()),"guard_work_per_receipt",nothing)))
end
