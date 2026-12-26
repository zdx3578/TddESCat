# Solve a finite separation problem on the live pullback witnesses.
# All indices are one based. No operation or predicate is parsed as GAP.
if LoadPackage("FinSetsForCAP", false) <> true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*", false);

StateVector := function(stream)
    local line, data;
    line := ReadLine(stream);
    if line = fail then Error("incomplete state request"); fi;
    data := List(SplitString(line, "", " \t\n\r"), Int);
    if not ForAll(data, IsInt) then Error("invalid state atoms"); fi;
    return data;
end;

StatePrint := function(tag, entries)
    Print(tag, " ", JoinStringsWithSeparator(List(entries, String), " "), "\n");
end;

# Search only clauses with no chosen separator. The result order is
# cardinality, total description cost, then the canonical column order.
StateCover := function(cuts, costs, universe, limit)
    local available, pending, unseen, byWitness, i, j, search, seen, used,
          best, exhausted, choice, incumbent;
    available := [];
    for i in [1..Length(cuts)] do
        if not IsEmpty(cuts[i]) and not ForAny(available, j -> cuts[i] = cuts[j]) then
            Add(available, i);
        fi;
    od;
    byWitness := List(universe, i -> []);
    for j in available do
        for i in cuts[j] do Add(byWitness[i], j); od;
    od;
    unseen := Filtered(universe, i -> IsEmpty(byWitness[i]));
    pending := Difference(universe, unseen);
    SortBy(pending, i -> Length(byWitness[i]));
    seen := NewDictionary([1], true);
    used := 0; exhausted := false; best := fail;
    search := function(selected, cost, remaining)
        local target, current, column, next, child;
        if exhausted then return; fi;
        if IsEmpty(remaining) then
            current := [Length(selected), cost, selected];
            if best = fail or current < best then best := current; fi;
            return;
        fi;
        if best <> fail and Length(selected) >= best[1] then return; fi;
        target := remaining[1];
        for column in byWitness[target] do
            child := Union(selected, [column]);
            if LookupDictionary(seen,child) <> fail then continue; fi;
            if used >= limit then exhausted := true; return; fi;
            used := used+1; MakeImmutable(child); AddDictionary(seen,child,true);
            next := Filtered(remaining, i -> not i in cuts[column]);
            search(child, cost+costs[column], next);
            if exhausted then return; fi;
        od;
    end;
    search([], 0, pending);
    if best = fail then choice := []; incumbent := 0;
    else choice := best[3]; incumbent := best[2]; fi;
    return [choice, unseen, used, exhausted, Length(available), incumbent];
end;

StateSolve := function(stream, header)
    local n, m, k, limit, started, domain, witness, left, right, costs, columns,
          cuts, i, values, arrow, equal, result, chosen, combined, product, image, total,
          agreements, remaining, code, count;
    n := header[1]; m := header[2]; k := header[3]; limit := header[4];
    if Minimum(header)<1 or n>2*m or m>65536 or k>8192 then Error("invalid cut domain"); fi;
    started := Runtime(); domain := FinSet1(n); witness := FinSet1(m);
    left := MapOfFinSets(witness,StateVector(stream),domain);
    right := MapOfFinSets(witness,StateVector(stream),domain);
    costs := StateVector(stream);
    if Length(costs)<>k or not IsSortedList(costs) or Minimum(costs)<1 then
        Error("invalid state costs");
    fi;
    columns := []; cuts := []; total := 0;
    for i in [1..k] do
        values := StateVector(stream);
        if Length(values)<>n or Set(values)<>[1..Maximum(values)] then Error("unbound state value"); fi;
        arrow := MapOfFinSets(domain,values,FinSet1(Maximum(values)));
        equal := EmbeddingOfEqualizer([PreCompose(left,arrow),PreCompose(right,arrow)]);
        Add(columns,arrow);
        Add(cuts,Difference([1..m],Set(AsList(equal))));
        total := total + Length(AsList(equal));
    od;
    result := StateCover(cuts,costs,[1..m],limit);
    chosen := result[1];
    # Recompress the realized image after each binary product. An unused
    # combination of values is never a new reachable information state.
    combined := MapOfFinSets(domain,ListWithIdenticalEntries(n,1),FinSet1(1));
    count := 0;
    for i in chosen do
        if count=0 then
            combined := columns[i];
        else
            product := UniversalMorphismIntoDirectProduct([Range(combined),Range(columns[i])],
                                                         [combined,columns[i]]);
            image := CoastrictionToImage(product);
            if PreCompose(image,ImageEmbedding(product)) <> product then Error("lost product binding"); fi;
            combined := image;
        fi;
        count := count+1;
    od;
    agreements := EmbeddingOfEqualizer([PreCompose(left,combined),PreCompose(right,combined)]);
    remaining := Set(AsList(agreements));
    if not result[4] and remaining <> result[2] then Error("incorrect separating cover"); fi;
    code := 1; if result[4] then code := 0; fi;
    StatePrint("solution",chosen);
    StatePrint("unresolved",remaining);
    StatePrint("classes",AsList(combined));
    StatePrint("work",[code,result[3],result[5],result[6],k+1,total,Maximum(0,count-1),Runtime()-started]);
end;

StateMain := function()
    local stream, header;
    stream := InputTextUser();
    Print("ready ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
          PackageInfo("FinSetsForCAP")[1].Version,"\n");
    if StateVector(stream) <> [0] then Error("unsupported state cache"); fi;
    while true do
        header := StateVector(stream);
        if header=[0] then break; fi;
        if Length(header)<>4 then Error("invalid cut request"); fi;
        StateSolve(stream,header);
    od;
    Print("finished 0\n");
    CloseStream(stream);
end;
StateMain();
QUIT_GAP(0);
