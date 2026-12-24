# A resident process. Read decimal integers only. No EvalString or execution
# of data. FinSetsForCAP finds all mixed projection fibers by an equalizer
# on sorted polarity boundaries, without materializing the direct product.
if LoadPackage("FinSetsForCAP", false) <> true then
    Error("FinSetsForCAP required");
fi;
SetPrintFormattingStatus("*stdout*", false);
ReadV21Numbers := function(stream)
    local line, numbers;
    line := ReadLine(stream);
    if line = fail then return fail; fi;
    numbers := List(SplitString(line,""," \t\n\r"),Int);
    if fail in numbers then Error("expected integers"); fi;
    return numbers;
end;

V21Subsets := List([0..127], mask -> Filtered([1..7],
    field -> RemInt(QuoInt(mask,2^(field-1)),2)=1));
SortBy(V21Subsets, fields -> [Length(fields),Sum(fields,field->2^(field-1))]);

# Sort by projected readout, then polarity. Each mixed fiber contributes
# exactly one positive -> negative adjacency. Different fibers can also
# produce such adjacencies. The CAP equalizer selects exactly the former.
V21Probe := function(positive,negative,fields)
    local rows, positions, labels, domain, base, legs, embedding, witnesses,
          position, differences, left, right, difference, index;
    rows := Concatenation(List(positive, row -> [row{fields},1,row]),
                          List(negative, row -> [row{fields},2,row]));
    Sort(rows);
    labels := [1];
    positions := [];
    for index in [1..Length(rows)-1] do
        if rows[index][2]=1 and rows[index+1][2]=2 then Add(positions,index); fi;
        if rows[index][1] = rows[index+1][1] then
            Add(labels,labels[index]);
        else
            Add(labels,labels[index]+1);
        fi;
    od;
    domain := FinSet1(Length(positions));
    base := FinSet1(Last(labels));
    legs := List([0,1],offset -> MapOfFinSets(domain,
        List(positions, index -> labels[index+offset]),base));
    embedding := EmbeddingOfEqualizer(legs);
    if Source(embedding) <> Equalizer(legs)
        or PreCompose(embedding,legs[1]) <> PreCompose(embedding,legs[2]) then
        Error("invalid boundary equalizer");
    fi;
    witnesses := positions{AsList(embedding)};
    differences := [];
    for position in witnesses do
        left := rows[position][3];
        right := rows[position+1][3];
        # Distinct rows within each polarity are a protocol invariant. If
        # the crossing is identical, one extra member on either side of this
        # same fiber suffices to witness a separable disagreement.
        if left=right then
            if position>1 and labels[position-1]=labels[position] then
                left := rows[position-1][3];
            elif position+2<=Length(rows) and labels[position+2]=labels[position] then
                right := rows[position+2][3];
            else
                continue;
            fi;
        fi;
        difference := Filtered([1..7],field -> left[field]<>right[field]);
        if IsEmpty(difference) then Error("duplicate polarity member"); fi;
        AddSet(differences,difference);
    od;
    return rec(differences:=differences,mixed:=Length(witnesses));
end;

# Eliminate a candidate only by a real pair with no distinguishing field
# in that candidate. The first surviving candidate in order is minimal.
# At termination every mixed fiber is a singleton on BOTH sides with the
# same full readout, so its count is exactly the inseparable-pair count.
V21Solve := function(positive,negative)
    local known, diagrams, fields, result, mask;
    known := [];
    diagrams := 0;
    for fields in V21Subsets do
        if ForAll(known,difference -> not IsEmpty(Intersection(fields,difference))) then
            result := V21Probe(positive,negative,fields);
            diagrams := diagrams+1;
            if IsEmpty(result.differences) then
                mask := Sum(fields,field->2^(field-1));
                return [mask,Length(positive)*Length(negative),result.mixed,diagrams];
            fi;
            UniteSet(known,result.differences);
        fi;
    od;
    Error("full projection failed to separate distinct inputs");
end;

V21Population := function(stream)
    local entries, rows, row, index;
    entries := ReadV21Numbers(stream);
    if Length(entries) <> 1 or entries[1] < 1 then Error("missing witness"); fi;
    rows := [];
    for index in [1..entries[1]] do
        row := ReadV21Numbers(stream);
        if Length(row) <> 7 then Error("malformed readout"); fi;
        Add(rows,row);
    od;
    if Length(Set(rows)) <> Length(rows) then Error("duplicate polarity member"); fi;
    return rows;
end;

V21Batch := function(stream,header)
    local answers, index, positive, negative, answer;
    answers := [];
    for index in [1..header[1]] do
        positive := V21Population(stream);
        negative := V21Population(stream);
        Add(answers,V21Solve(positive,negative));
    od;
    Print("covers ",Length(answers)," ",Sum(answers,answer->answer[4]),"\n");
    for answer in answers do
        Print(answer[1]," ",answer[2]," ",answer[3],"\n");
    od;
end;

# Compute the common part of two finite, fully defined partial forecasts
# on the overlap of their domains. The caller excludes missing readings.
V21Overlap := function(stream,count)
    local selected,other,domain,colors,legs,embedding,indices;
    selected := [];
    other := [];
    while Length(selected)<count do
        Append(selected,ReadV21Numbers(stream));
        Append(other,ReadV21Numbers(stream));
    od;
    if Length(selected)<>Length(other) or IsEmpty(selected) then Error("invalid overlap"); fi;
    domain := FinSet1(Length(selected));
    colors := FinSet1(256);
    legs := List([selected,other],values->MapOfFinSets(domain,values+1,colors));
    embedding := EmbeddingOfEqualizer(legs);
    indices := AsList(embedding);
    Print("same");
    for domain in indices do Print(" ",domain); od;
    Print("\n");
end;

V21Run := function()
    local stream,header;
    stream := InputTextUser();
    Print("ready ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
          PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        header := ReadV21Numbers(stream);
        if header=fail or header=[0] then break; fi;
        if Length(header)=2 and header[1]=-2 then V21Overlap(stream,header[2]); continue; fi;
        if Length(header)<>1 or header[1]<1 then Error("bad request"); fi;
        V21Batch(stream,header);
    od;
    Print("finished\n");
    CloseStream(stream);
end;
V21Run();
QUIT_GAP(0);
