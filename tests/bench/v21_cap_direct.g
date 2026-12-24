# Primary audit over strict public streams only. This process neither loads
# Julia nor consumes its forecasts, edit lists, object identities or scores.
if LoadPackage("FinSetsForCAP",false) <> true then
    Error("FinSetsForCAP required");
fi;
SetPrintFormattingStatus("*stdout*",false);
V21Palette := FinSet1(256);
V21Nibbles := ListWithIdenticalEntries(256,fail);
for index in [1..16] do
    V21Nibbles[IntChar("0123456789abcdef"[index])+1] := index-1;
od;

# A row-major public observation is a map from sites to bytes, translated
# to one-based values only at the FinSetsForCAP boundary.
V21Frame := function(payload,offset,sites)
    local colors, index, left, right;
    colors := EmptyPlist(Cardinality(sites));
    for index in [1..Cardinality(sites)] do
        left := V21Nibbles[IntChar(payload[offset+2*index-1])+1];
        right := V21Nibbles[IntChar(payload[offset+2*index])+1];
        if left=fail or right=fail then Error("malformed frame byte"); fi;
        Add(colors,1+16*left+right);
    od;
    return MapOfFinSets(sites,colors,V21Palette);
end;

# The complement of the equalizer embedding supplies all edited sites.
# Applying just those writes must give back the observed map pointwise.
V21Rebuild := function(before,after)
    local embedding, unchanged, changed, old, observed, reconstructed;
    embedding := EmbeddingOfEqualizer([before,after]);
    unchanged := AsList(embedding);
    changed := Difference([1..Cardinality(Source(before))],unchanged);
    old := AsList(before);
    observed := AsList(after);
    if Length(unchanged)+Length(changed)<>Length(old) or
        Length(unchanged)<>Cardinality(Source(embedding)) or
        ForAny(changed,site->old[site]=observed[site]) then
        Error("inconsistent equalizer partition");
    fi;
    reconstructed := ShallowCopy(old);
    reconstructed{changed} := observed{changed};
    if reconstructed<>observed then Error("lossy public change"); fi;
    return changed;
end;

V21Direct := function()
    local stream, line, fields, capture, command, step, before, extent, number,
        aligned, shape, width, payload, sites, phases, phase, prior, current,
        changed, endpoint, touched, counts, rebuilt, restored, captures;
    stream := InputTextUser();
    capture := fail;
    command := fail;
    before := fail;
    step := 0;
    captures := [];
    Print("capture\tstep\taction\tcolumn\trow\tcontinuous\twindows\tendpoint",
          "\twindow_edits\trestored_sites\tphase_counts\n");
    while true do
        line := ReadLine(stream);
        if line=fail then break; fi;
        fields := SplitString(line,""," \t\n\r");
        if Length(fields)=2 and fields[1]="reset" then
            if command<>fail or (capture<>fail and step=0)
                or fields[2] in captures then Error("bad reset"); fi;
            capture := fields[2];
            Add(captures,capture);
            before := fail;
            step := 0;
        elif Length(fields)=4 and fields[1]="command" then
            if before=fail or command<>fail then Error("unpaired command"); fi;
            command := List(fields{[2..4]},Int);
            if fail in command or not command[1] in [1..7] then Error("invalid command"); fi;
        elif Length(fields)=6 and fields[1]="observe" then
            if capture=fail then Error("missing source"); fi;
            number := Int(fields[2]);
            aligned := Int(fields[3]);
            shape := [Int(fields[4]),Int(fields[5])];
            payload := fields[6];
            if not aligned in [0,1] or fail in shape or Minimum(shape)<1 then
                Error("invalid observation");
            fi;
            width := 2*Product(shape);
            phases := QuoInt(Length(payload),width);
            if phases<1 or Length(payload)<>width*phases then Error("incomplete observation"); fi;
            sites := FinSet1(Product(shape));
            if command=fail then
                # Initial or in-game reset. Never bridge it to an earlier frame.
                if number<>step or aligned<>0 then Error("invalid reset receipt"); fi;
                extent := shape;
                before := V21Frame(payload,width*(phases-1),sites);
                continue;
            fi;
            step := step+1;
            if number<>step or before=fail or extent<>shape then
                Error("missing or incomparable predecessor");
            fi;
            if command[1]=7 and aligned=1 then Error("undo cannot enter continuous history"); fi;
            counts := [];
            touched := [];
            prior := before;
            if aligned=1 then
                for phase in [1..phases] do
                    current := V21Frame(payload,width*(phase-1),sites);
                    changed := V21Rebuild(prior,current);
                    UniteSet(touched,changed);
                    Add(counts,Length(changed));
                    prior := current;
                od;
                # A one-window observation has the same source and target.
                if phases=1 then endpoint := changed;
                else endpoint := V21Rebuild(before,current); fi;
                if not IsSubset(touched,endpoint) then Error("unwitnessed net write"); fi;
                restored := Length(touched)-Length(endpoint);
                rebuilt := Sum(counts);
            else
                # Undo, terminal, reset and level boundaries do not supply
                # internal windows to the continuous analysis. Raw endpoint only.
                current := V21Frame(payload,width*(phases-1),sites);
                endpoint := V21Rebuild(before,current);
                restored := -1;
                rebuilt := -1;
            fi;
            Print(capture,"\t",step,"\t",command[1],"\t",command[2],"\t",command[3],
                  "\t",aligned,"\t",phases,"\t",Length(endpoint),"\t",rebuilt,"\t",restored,"\t");
            if aligned=1 then Print(JoinStringsWithSeparator(List(counts,String),","));
            else Print("-"); fi;
            Print("\n");
            before := current;
            command := fail;
        else
            Error("invalid public stream record");
        fi;
    od;
    if command<>fail or capture=fail or step=0 then Error("incomplete public stream"); fi;
    CloseStream(stream);
end;
V21Direct();
QUIT_GAP(0);
