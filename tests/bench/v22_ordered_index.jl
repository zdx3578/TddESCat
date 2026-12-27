# Consume v22_adjacent_prefix.py records. Query before opening the next receipt.
using TddESCat
import JSON
const A = TddESCat.AdjacentEffects

function selected(bank, frame, menu, commands)
    group = get(bank.questions, (menu, frame), nothing)
    [isnothing(group) ? Int[] : get(group, c, Int[]) for c in commands]
end

function scanned(bank, frame, menu, commands)
    [findall(r -> r.command == c && r.menu == menu && r.prior == frame, bank.cases) for c in commands]
end

function verify(bank, frame, menu, commands)
    args = (bank, frame, menu, commands)
    expect = scanned(args...)
    @assert expect == selected(args...)
    # Rebuild exactly as a private historical cursor does after dropping one source.
    if !isempty(bank.cases)
        remaining = copy(bank.cases)
        deleteat!(remaining, cld(length(remaining), 2))
        restored = A.OrderedBank(remaining, 0, copy(bank.clock), copy(bank.projected))
        without = (restored, copy(frame), copy(menu), commands)
        @assert selected(without...) == scanned(without...)
    end
    @assert selected(args...) == expect
    (; commands=length(commands), scanned_rows=length(bank.cases)*length(commands),
       supported_rows=sum(length, expect; init=0), withdrawn=Int(!isempty(bank.cases)))
end

function replay(io)
    game = event = ""
    steps = requested = 0
    bank = A.OrderedBank()
    menu = Int[]
    prior = zeros(UInt8,0,0)
    pending = false
    for line in eachline(io)
        row = JSON.parse(line)
        if haskey(row, "game")
            @assert steps == requested && !pending
            game, requested, steps = row["game"], row["count"], 0
            bank = A.OrderedBank()
            event = ""
        elseif haskey(row, "step")
            @assert !pending && !isempty(event) && row["step"] == steps+1
            steps += 1
            pending = true
            stats = verify(bank, prior, menu, A.Command[Tuple(c) for c in row["commands"]])
            println(JSON.json((;game,step=steps,event,stats...)))
        else
            command = Tuple(row["command"])
            @assert pending == (first(command) != 0)
            pending = false
            frames = [permutedims(reshape(hex2bytes(x),64,64)) for x in row["frames"]]
            if row["boundary"] == "continuous"
                change = A.concrete(row["event"], event, command, prior, frames)
                A.ordered_learn!(bank, prior, change; menu)
            elseif row["boundary"] in ("frame_domain_changed","level_changed")
                bank = A.OrderedBank()
            else
                A.ordered_break!(bank)
            end
            menu = sort!(unique!(Int.(row["menu"])))
            event, prior = row["event"], last(frames)
        end
    end
    @assert steps == requested > 0 && !pending
end

replay(stdin)
