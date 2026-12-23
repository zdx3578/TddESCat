# These projects exchange only ordered evidence tokens, never expected answers.
function each_layer(f,paths)
    length(paths)==2 && !ispath(paths[2]) || error("Expected input and fresh output")
    open(paths[2],"w") do io
        for (i,line) in enumerate(eachline(paths[1]))
            parts=split(line)
            first(parts) in ("closed","open") || error("Unbound completion")
            rows=String.(parts[2:end])
            function deliver(scheme,keys,events)
                n=first(parts)=="closed" ? string(length(keys)) : "?"
                println(io,join((i,scheme,n,join(sort!(collect(keys)),","),join(events,",")),"|"))
            end
            f(rows,deliver)
        end
    end
end
