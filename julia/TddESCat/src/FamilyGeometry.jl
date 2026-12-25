# Generate different centre readings on the same support. Integer screen
# coordinates require an explicit rounding convention.
function member_centre(op,positions)
    isempty(positions) && return nothing
    function coordinate(axis)
        n=length(positions)
        if op==:bounds_centre
            lower,upper=extrema(p[axis] for p in positions)
            return fld(Base.checked_add(lower,upper),2)
        elseif op==:median_site
            data=sort!(Int[p[axis] for p in positions])
            return data[cld(n,2)]
        end
        total=foldl(Base.checked_add,(p[axis] for p in positions);init=0)
        op==:lower_mean && return fld(total,n)
        op==:upper_mean && return cld(total,n)
        op==:nearest_mean && return div(total,n,RoundNearest)
        error("unknown aggregate")
    end
    ntuple(coordinate,2)
end
const SiteAggregates=(:bounds_centre,:lower_mean,:upper_mean,:nearest_mean,:median_site)
