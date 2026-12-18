# Only the oriented axes of the public image are known. A local support
# admits several tilings. None of them licenses a hidden board or a turn.
const CLICK_GRID_VERSION=1

function grid_to_screen(origin,unit,offset,denominator;direction="screen_xy")
    origin isa Tuple && length(origin)==2 && all(coord,origin) || return nothing
    direction=="screen_xy" && strict_integer(unit) && 1<=unit<=64 &&
        strict_integer(denominator) && 1<=denominator<=64 &&
        (offset isa Tuple || offset isa AbstractVector) && length(offset)==2 && all(coord,offset) ||
        return nothing
    # Coordinates in a public click contract are a reduced rational pair.
    numerator=(Int(offset[1]),Int(offset[2]))
    gcd(denominator,numerator...)==1 || return nothing
    scaled=numerator .* unit
    remainder=rem.(scaled,denominator)
    all(iszero,remainder) || return nothing
    point=origin .+ div.(scaled,denominator)
    all(coord,point) || return nothing
    inverse=relative_click(point,origin,unit)
    inverse.offset==numerator && inverse.denominator==denominator || return nothing
    return (;point,remainder,cell=div.(point .- origin,unit))
end

function click_grid_basis(view,i)
    support=view.regions.groups[i]
    origin=anchor(support)
    grid=support_grid(support)
    # A subdivision of a complete uniform square tiling is complete too.
    units=[u for u in 1:grid.unit if grid.unit%u==0]
    appearance=semantic_hash(grid.canonical)
    return (;root=view.roots[i],origin,cells=length(support),pigment=Int(last(first(support))),
        template=grid.unit==1 ? appearance : semantic_hash(shape_template(support)),
        kind=view.kinds[i],alternatives=view.alternatives[i],
        unit=grid.unit,units,geometry=semantic_hash([(x,y) for (x,y,_) in grid.canonical]),
        appearance)
end

function click_grid_point(view,point,readers,bases)
    x,y=point
    owner=view.regions.owner
    checkbounds(Bool,owner,y+1,x+1) ||
        return (;point,readers,root=nothing,kind=:unread,mappings=(),inverse=:unread)
    i=owner[y+1,x+1]
    basis=get!(() -> click_grid_basis(view,i),bases,view.roots[i])
    mappings=map(basis.units) do unit
        ratio=relative_click(point,basis.origin,unit)
        proof=grid_to_screen(basis.origin,unit,ratio.offset,ratio.denominator)
        !isnothing(proof) && proof.point==point && owner[proof.point[2]+1,proof.point[1]+1]==i ||
            error("Grid inverse missed the original public component")
        (;unit,ratio.offset,ratio.denominator,proof.remainder,proof.cell)
    end
    # Identity of the addressed public support only. The mechanism's effect
    # may be remote, and an enclosed or boundary role remains ambiguous.
    return (;point,readers,basis.root,basis.kind,mappings,inverse=basis.kind)
end

function public_click_grid(view,before,action,candidates)
    sources=NamedTuple[]
    readers=Dict{Pixel,Vector{Int}}()
    for (index,c) in enumerate(candidates)
        a=c.action
        a["id"]==6 || continue
        p=(a["x"],a["y"])
        length(a)==3 && all(coord,p) || error("Invalid click candidate")
        push!(get!(Vector{Int},readers,p),index)
        push!(sources,(;index,c.question,c.source,c.reason,c.ready))
    end
    if action["id"]==6
        p=(action["x"],action["y"])
        all(coord,p) || error("Invalid selected click")
        get!(Vector{Int},readers,p)
    end
    bases=Dict{Int,NamedTuple}()
    points=[click_grid_point(view,p,readers[p],bases) for p in sort!(collect(keys(readers)))]
    return (;version=CLICK_GRID_VERSION,before,direction="screen_xy",sources,
        bases=[bases[r] for r in sort!(collect(keys(bases)))],points)
end

# Decisions already seal all reader definitions and the predecessor. Store
# one commitment to the reproducible candidate table and the dispatched
# address, without copying every unselected component into the ticket.
function frozen_click_grid(view,before,action,candidates)
    grid=public_click_grid(view,before,action,candidates)
    address=if action["id"]==6
        point=(action["x"],action["y"])
        hit=only(h for h in grid.points if h.point==point)
        basis=isnothing(hit.root) ? nothing : only(b for b in grid.bases if b.root==hit.root)
        (;hit...,basis)
    end
    counts=NamedTuple{CLICK_BINDING_CLASSES}(Tuple(count(p->p.kind==k,grid.points) for k in CLICK_BINDING_CLASSES))
    return (;grid.version,grid.before,grid.direction,counts,point_count=length(grid.points),
        reader_count=length(grid.sources),multi_unit=count(p->length(p.mappings)>1,grid.points),
        seal=role_digest(grid),address)
end

function verify_click_grid_hit(domain,regions)
    grid=domain.grid_to_screen
    hit=grid.address
    grid.version===CLICK_GRID_VERSION && grid.before==domain.before && grid.direction=="screen_xy" &&
        !isnothing(hit) && hit.point==domain.selected.point || error("Click grid lost its original address")
    view=click_binding_view(regions)
    bases=Dict{Int,NamedTuple}()
    original=click_grid_point(view,hit.point,hit.readers,bases)
    basis=get(bases,original.root,nothing)
    hit==(;original...,basis) && click_binding_site(view,hit.point)==domain.selected ||
        error("Changed grid ratio, inverse role or support")
end
