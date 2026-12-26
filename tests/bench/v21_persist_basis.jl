# Describe the public support at the root. A reader can independently bind
# the role on all cited frames and check the conditional selection labels.
function basis_log(c)
    data=String[]
    offsets(cells)=join((join(p,':') for p in cells),';')
    sources(rows)=join((s.row.event for s in rows),':')
    displacements(dictionary)=isempty(dictionary) ? "-" : join((join((cmd...,dictionary[cmd]...),':')
        for cmd in sort!(collect(keys(dictionary)))),';')
    if !isnothing(c.contact)
        model=c.contact
        b=model.shape
        push!(data,join(("contact",sources(model.samples),offsets(b.shell),offsets(b.core),
            Int(b.pigment),Int(b.signal),b.copies,displacements(model.law.motions)),','))
    end
    if !isnothing(c.path)
        path=c.path
        t=path.track
        b=t.basis
        push!(data,join(("track",sources(t.history),offsets(b.mask),Int(b.primary),
            Int(b.secondary),join(path.rule.return_command,':'),join(path.rule.periods,':'),
            displacements(path.rule.motions)),','))
    end
    join(data,'|')
end
