# A remote pattern can change on entry into a distinct substrate.
# Retain every entry and non-entry, including when the pattern stands
# still. The current phase is always read from the new public image.
struct TransitVisit
    row::RebindEvent
    entered::Vector{Vector{UInt8}}
    covered::BitSet
    restart::Bool
end

mutable struct TransitPanel
    x::Int
    y::Int
    initial::Matrix{UInt8}
    turn::Int
    stimulus::Vector{Vector{UInt8}}
    rest::Union{Nothing,Matrix{UInt8}}
    conflict::Union{Nothing,RebindEvent}
end

mutable struct TransitPanels
    visits::Vector{TransitVisit}
    pattern::Union{Nothing,TransitPanel}
end
TransitPanels()=TransitPanels(TransitVisit[],nothing)

function transit_visiting(shape,frame,before,after)
    entered=Vector{UInt8}[]
    covered=BitSet()
    for (p,q) in zip(before,after)
        if p!=q
            terrain=transit_texture(shape.form,q,frame)
            all(==(shape.ground),terrain) || push!(entered,terrain)
        end
        for (u,v) in (p,q), (x,y,_) in shape.form
            push!(covered,(u+x)*size(frame,1)+v+y+1)
        end
    end
    sort!(entered)
    (;entered,covered)
end

function transit_panel_read(panel,frame)
    h,w=size(panel.initial)
    frame[panel.y+1:panel.y+h,panel.x+1:panel.x+w]
end

function transit_panel_clear(panel,frame,covered)
    h,w=size(panel.initial)
    all((panel.x+x)*size(frame,1)+panel.y+y ∉ covered for x in 0:w-1 for y in 1:h)
end

# Restrict the search to changed connected copies of a pigment shared
# with the actor. Verify every cell of the proposed transformation, not
# only the members where unlike colours made it visible.
function transit_panel_discover(shape,visit)
    visit.restart && return nothing
    isempty(visit.entered) && return nothing
    a,b=visit.row.before,visit.row.after
    result=nothing
    for body in rebind_bodies(a)
        body.mixed && continue
        body.primary in shape.pigments || continue
        x,y=body.column,body.row
        old=a[y+1:y+body.height,x+1:x+body.width]
        next=b[y+1:y+body.height,x+1:x+body.width]
        old==next && continue
        turns=Int[t for t in 1:3 if rotl90(old,t)==next]
        length(turns)==1 || continue
        panel=TransitPanel(x,y,old,only(turns),visit.entered,nothing,nothing)
        transit_panel_clear(panel,a,visit.covered) || continue
        isnothing(result) || return nothing
        result=panel
    end
    result
end

function transit_panel_valid!(panel,visit)
    a,b=visit.row.before,visit.row.after
    transit_panel_clear(panel,a,visit.covered) || return false
    old=transit_panel_read(panel,a)
    next=transit_panel_read(panel,b)
    any(t->rotl90(panel.initial,t)==old,0:3) || return false
    if visit.restart
        if isnothing(panel.rest)
            any(t->rotl90(panel.initial,t)==next,0:3) || return false
            panel.rest=next
        end
        return next==panel.rest
    end
    expected=visit.entered==panel.stimulus ? rotl90(old,panel.turn) : old
    next==expected
end

function transit_panel_learn!(model,row,before,after,restart)
    bank=model.panels
    panel=bank.pattern
    !isnothing(panel) && !isnothing(panel.conflict) && return
    visit=transit_visiting(model.shape,row.before,before,after)
    sample=TransitVisit(row,visit.entered,visit.covered,restart)
    push!(bank.visits,sample)
    if isnothing(panel)
        panel=transit_panel_discover(model.shape,sample)
        isnothing(panel) && return
        bank.pattern=panel
        evidence=bank.visits
    else
        evidence=(sample,)
    end
    for prior in evidence
        if !transit_panel_valid!(panel,prior)
            panel.conflict=prior.row
            return
        end
    end
end

# A previously unseen orientation may have held members. Transport the
# prior inactive or active pair together and verify both images, so every
# such member has an earlier identical relative hold as a witness.
function transit_panel_witness(bank,old,next,restart,contact)
    panel=bank.pattern
    for visit in Iterators.reverse(bank.visits)
        restart==visit.restart || continue
        contact==(visit.entered==panel.stimulus) || continue
        a=transit_panel_read(panel,visit.row.before)
        b=transit_panel_read(panel,visit.row.after)
        for t in 0:3
            rotl90(a,t)==old && rotl90(b,t)==next && return true
        end
    end
    false
end

function transit_panel_predict(model,frame,before,forecast,trace,requested,clock)
    bank=model.panels
    panel=bank.pattern
    isnothing(panel) && return nothing
    if !isnothing(panel.conflict)
        rebind_note!(trace,:transit_panel,:counterexample,model.evidence;
            support=(),conflict=(panel.conflict,))
        return nothing
    end
    visit=transit_visiting(model.shape,frame,before,forecast.after)
    transit_panel_clear(panel,frame,visit.covered) || return nothing
    old=transit_panel_read(panel,frame)
    any(t->rotl90(panel.initial,t)==old,0:3) || return nothing
    contact=visit.entered==panel.stimulus
    restart=forecast.restart
    next=restart ? panel.rest : contact ? rotl90(old,panel.turn) : old
    isnothing(next) && return nothing
    h,w=size(old)
    if old==next
        any(q->panel.x<=q[1]<panel.x+w && panel.y<=q[2]<panel.y+h,requested) || return nothing
    end
    transit_panel_witness(bank,old,next,restart,contact) || return nothing
    dst=Dict{RebindPoint,UInt8}()
    for x in 1:w, y in 1:h
        u,v=panel.x+x-1,panel.y+y-1
        haskey(clock,u*size(frame,1)+v+1) && return nothing
        dst[(u,v)]=next[y,x]
    end
    dst
end
