# Full-table check of finite decoder obligations. The observable codes are
# already the enumerated image. Construct the factor or exhibit a conflicting
# pair of maps from the singleton. Avoid enumerating a function space.
if LoadPackage("FinSetsForCAP",false)<>true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*",false);

VerifyViewFactor := function(category, numbers)
    local size, inputs, targets, keys, domain, observed, result, projection, answer,
          first, row, label, other, point, left, right, decoder;
    size := numbers[1];
    if size < 1 or Length(numbers) <> 2*size+1 or Minimum(numbers) < 1 then
        Error("invalid finite table");
    fi;
    inputs := numbers{[2..size+1]};
    targets := numbers{[size+2..2*size+1]};
    if Set(inputs) <> [1..Length(Set(inputs))] or Set(targets) <> [1..Length(Set(targets))] then
        Error("noncanonical carrier");
    fi;
    keys := [1..size];
    domain := FinSet(category, keys);
    observed := FinSet(category, Set(inputs));
    result := FinSet(category, Set(targets));
    projection := MapOfFinSets(domain, List(keys, row -> [row,inputs[row]]), observed);
    answer := MapOfFinSets(domain, List(keys, row -> [row,targets[row]]), result);
    first := [];
    for row in keys do
        label := inputs[row];
        if not IsBound(first[label]) then
            first[label] := row;
        elif targets[first[label]] <> targets[row] then
            other := first[label];
            point := FinSet(category,[1]);
            left := MapOfFinSets(point,[[1,other]],domain);
            right := MapOfFinSets(point,[[1,row]],domain);
            if PreCompose(left,projection) <> PreCompose(right,projection)
               or PreCompose(left,answer) = PreCompose(right,answer) then
                Error("non-witness");
            fi;
            Print("reject ",other," ",row,"\n");
            return;
        fi;
    od;
    decoder := MapOfFinSets(observed,
        List([1..Length(first)], label -> [label,targets[first[label]]]), result);
    if PreCompose(projection,decoder) <> answer then
        Error("decoder does not recover the original map");
    fi;
    Print("factor ",JoinStringsWithSeparator(List([1..Length(first)],label->String(decoder(label)))," "),"\n");
end;

ReadViewFactors := function()
    local channel, line, category;
    category := CategoryOfFiniteSets();
    channel := InputTextUser();
    Print("ready ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
          PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        line := ReadLine(channel);
        if line = fail then Error("incomplete input"); fi;
        if line = "end\n" then break; fi;
        VerifyViewFactor(category, List(SplitString(line," \n"),Int));
    od;
end;

ReadViewFactors();
QUIT_GAP(0);
