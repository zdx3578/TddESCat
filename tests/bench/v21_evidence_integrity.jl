# Produce the actual Julia sparse edits. The Python auditor independently
# checks every edit against the original row-major public frames.
include(joinpath(@__DIR__, "..", "..", "julia", "TddESCat", "src", "AdjacentEffects.jl"))
using .AdjacentEffects: concrete

function send_edits(edits)
    packed = UInt8[]
    sizehint!(packed, 4 * length(edits))
    for (column, row, prior, observed) in edits
        push!(packed, column, row, prior, observed)
    end
    print(bytes2hex(packed))
end

function audit_stream()
    initial = nothing
    for line in eachline()
        number, action, column, row, height, width, payload = split(line)
        command = parse.(Int, (action, column, row))
        source = reshape(hex2bytes(payload), parse(Int, width), parse(Int, height), :)
        frames = [permutedims(view(source, :, :, phase)) for phase in axes(source, 3)]
        if first(command) == 0
            # A reset supplies a fresh anchor. Never infer a transition from
            # the previous game or the previous episode to the new anchor.
            initial = first(frames)
            print(bytes2hex(vec(permutedims(initial))), '|')
            frames = frames[2:end]
            before = "anchor"
        else
            before = string(parse(Int, number) - 1)
        end
        if !isempty(frames)
            change = concrete(String(number), before, command, initial, frames)
            change.event == number && change.before == before && change.command == command &&
                change.extent == size(initial) || error("changed event identity")
            for window in change.windows
                send_edits(window)
                print('|')
            end
            send_edits(change.endpoint)
            initial = last(frames)
        end
        println()
        flush(stdout)
    end
end

audit_stream()
