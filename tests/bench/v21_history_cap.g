# Finite observed questions. The input contains decimal atom IDs only.
# Same-key rows form runs after sorting. Equal answers inside a run are
# contiguous too, so one shared occurrence links adjacent tiles exactly.
if LoadPackage("FinSetsForCAP", false) <> true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*", false);

HistoryNumbers := function(stream)
    local line, values;
    line := ReadLine(stream);
    if line = fail then Error("truncated input"); fi;
    values := List(SplitString(line, "", " \n\t\r"), Int);
    if fail in values then Error("expected decimal atoms"); fi;
    return values;
end;

HistoryWrite := function(tag, entries)
    Print(tag, " ", JoinStringsWithSeparator(List(entries, String), " "), "\n");
end;

HistorySameKey := function(a, b)
    return a[1] = b[1] and a[2] = b[2];
end;

# First quotient is the input partition. The second quotient retains
# exactly the distinction of answer values on that same fiber.
HistoryNative := function(labels, outputs)
    local domain, q, r, legs, a, b, input, agreement, left, right, refined;
    domain := FinSet1(Length(labels));
    q := MapOfFinSets(domain, labels, FinSet1(Maximum(labels)));
    r := MapOfFinSets(domain, outputs, FinSet1(Maximum(outputs)));
    legs := [q, q];
    a := ProjectionInFactorOfFiberProduct(legs, 1);
    b := ProjectionInFactorOfFiberProduct(legs, 2);
    if PreCompose(a, q) <> PreCompose(b, q) then Error("broken self pullback"); fi;
    input := ProjectionOntoCoequalizer([a, b]);
    if PreCompose(a, input) <> PreCompose(b, input) then Error("broken input quotient"); fi;
    agreement := EmbeddingOfEqualizer([PreCompose(a, r), PreCompose(b, r)]);
    left := PreCompose(agreement, a);
    right := PreCompose(agreement, b);
    refined := ProjectionOntoCoequalizer([left, right]);
    if PreCompose(left, r) <> PreCompose(right, r) or
       PreCompose(left, refined) <> PreCompose(right, refined) then
        Error("broken answer quotient");
    fi;
    return [AsList(input), AsList(refined), Length(AsList(a)), Length(AsList(agreement))];
end;

# Transport the two quotient labels to concrete occurrence IDs. An
# overlapping first occurrence already has the preceding tile's labels.
HistoryJoin := function(rows, offset, ids, result)
    local names, i, row;
    names := [];
    for i in [1..Length(ids)] do
        row := rows[offset+i-1][4];
        if not IsBound(names[ids[i]]) then names[ids[i]] := result[row]; fi;
        result[row] := names[ids[i]];
    od;
end;

HistorySummary := function(q, r)
    local n, sizes, joint, peak, classes, i, all, refined;
    n := Length(q);
    sizes := ListWithIdenticalEntries(n, 0);
    joint := ListWithIdenticalEntries(n, 0);
    peak := ListWithIdenticalEntries(n, 0);
    for i in [1..n] do
        sizes[q[i]] := sizes[q[i]] + 1;
        joint[r[i]] := joint[r[i]] + 1;
    od;
    for i in [1..n] do
        if q[q[i]] <> q[i] or r[r[i]] <> r[i] or q[r[i]] <> q[i] then
            Error("inconsistent quotient representatives");
        fi;
        if joint[r[i]] > peak[q[i]] then peak[q[i]] := joint[r[i]]; fi;
    od;
    classes := Filtered([1..n], i -> sizes[i] > 0);
    all := Sum(sizes, i -> i*i);
    refined := Sum(joint, i -> i*i);
    return [n, Length(classes), Number(classes, i -> sizes[i]>1),
            n-Number(classes, i -> sizes[i]=1), Number(classes, i -> sizes[i]>peak[i]),
            n-Sum(peak), all, refined, Number(joint, i -> i>0)];
end;

HistoryQuestion := function(stream, n, width, cache)
    local rows, q, r, selected, i, entry, offset, stop, labels, outputs,
          key, answer, atoms, index, result, compute, started, costs, bridge;
    started := Runtime();
    rows := [];
    for i in [1..n] do
        entry := HistoryNumbers(stream);
        if Length(entry) <> 3 or Minimum(entry) < 1 then Error("bad observation"); fi;
        Add(entry, i);
        Add(rows, entry);
    od;
    Sort(rows);
    selected := [];
    for i in [1..n] do
        if (i>1 and HistorySameKey(rows[i-1],rows[i])) or
           (i<n and HistorySameKey(rows[i],rows[i+1])) then
            Add(selected, rows[i]);
        fi;
    od;
    q := [1..n];
    r := [1..n];
    costs := ListWithIdenticalEntries(12, 0);
    offset := 1;
    while offset <= Length(selected) do
        stop := Minimum(offset+width-1, Length(selected));
        labels := [];
        atoms := [];
        outputs := [];
        for i in [offset..stop] do
            if i=offset then
                Add(labels, 1);
            elif HistorySameKey(selected[i-1],selected[i]) then
                Add(labels, Last(labels));
            else
                Add(labels, Last(labels)+1);
            fi;
            answer := selected[i][3];
            index := Position(atoms, answer);
            if index = fail then
                Add(atoms, answer);
                index := Length(atoms);
            fi;
            Add(outputs, index);
        od;
        # Exact equality pattern, including cross-key equal answers.
        # No game, location, absolute atom or physical answer is cached.
        key := Concatenation(labels, [0], outputs);
        result := LookupDictionary(cache.dictionary, key);
        compute := result = fail;
        if compute then
            result := HistoryNative(labels, outputs);
            if cache.count < cache.limit then
                MakeImmutable(key);
                AddDictionary(cache.dictionary, key, result);
                cache.count := cache.count + 1;
            fi;
        fi;
        HistoryJoin(selected, offset, result[1], q);
        HistoryJoin(selected, offset, result[2], r);
        costs[1] := costs[1]+1;
        costs[2] := costs[2]+Length(labels);
        costs[3] := Maximum(costs[3],Length(labels));
        costs[4] := costs[4]+Length(labels)^2;
        costs[5] := costs[5]+result[3];
        costs[6] := costs[6]+result[4];
        if compute then
            costs[7] := costs[7]+1;
            costs[8] := costs[8]+Length(labels)^2;
            costs[9] := costs[9]+result[3];
            costs[10] := costs[10]+result[4];
        fi;
        bridge := stop < Length(selected) and HistorySameKey(selected[stop], selected[stop+1]);
        if bridge then
            offset := stop;
            costs[11] := costs[11]+1;
        else
            offset := stop+1;
        fi;
    od;
    HistoryWrite("classes", HistorySummary(q, r));
    HistoryWrite("input", q);
    HistoryWrite("refined", r);
    costs[12] := Runtime()-started;
    HistoryWrite("work", costs);
end;

HistoryStream := function()
    local stream, header, cache;
    stream := InputTextUser();
    Print("ready ", GAPInfo.Version, " ", PackageInfo("CAP")[1].Version, " ",
          PackageInfo("FinSetsForCAP")[1].Version, "\n");
    header := HistoryNumbers(stream);
    if Length(header) <> 1 or header[1] < 0 or header[1] > 65536 then Error("invalid cache bound"); fi;
    cache := rec(limit:=header[1], count:=0, dictionary:=NewDictionary([1], true));
    while true do
        header := HistoryNumbers(stream);
        if header = [0] then break; fi;
        if Length(header) <> 2 or header[1] < 1 or header[2] < 2 or header[2] > 64 then
            Error("invalid query or tile width");
        fi;
        HistoryQuestion(stream, header[1], header[2], cache);
    od;
    Print("finished ",cache.count,"\n");
    CloseStream(stream);
end;
HistoryStream();
QUIT_GAP(0);
