# 只读验证。由 native_review.py 在隔离的 GAP 进程中载入仓库两份函数定义。
# 同时需要细化、反例和可用部分类间作用时，在同一组输入上从细化证明导出作用。
ObservedActionReview := function(question)
    local answer, count, failed, first, table, witnesses, support, position, key, previous,
          projection, target, inclusion, restricted, action, source, range, code, canonical,
          raw, checked, activeClasses;
    count := Length(question.keys);
    answer := ActionProjection(question.keys, question.reads, question.nexts);
    failed := answer{[count+5..2*count+4]};
    first := []; table := []; witnesses := []; support := []; activeClasses := [];
    for position in [1..count] do
        key := question.keys[position];
        if not IsBound(first[key]) then first[key] := position; fi;
        previous := first[key];
        if failed[position] = 1 then
            if question.answers[position] <> question.answers[previous] and
               not IsBound(witnesses[key]) then witnesses[key] := [previous,position]; fi;
        else
            if question.answers[position] <> question.answers[previous] then Error("false acceptance"); fi;
            Add(support,position);
            if not IsBound(table[key]) then Add(activeClasses,key); fi;
            table[key] := question.answers[position];
        fi;
    od;
    if Number([1..Length(witnesses)],position->IsBound(witnesses[position])) <> answer[4] then Error("missing witness"); fi;
    checked := [];
    if not IsEmpty(support) then
        source := FinSet1(count);
        range := FinSet1(Maximum(question.answers));
        projection := MapOfFinSets(source,question.keys,FinSet1(Maximum(question.keys)));
        target := MapOfFinSets(source,question.answers,range);
        inclusion := MapOfFinSets(FinSet1(Length(support)),support,source);
        restricted := CoastrictionToImage(PreCompose(inclusion,projection));
        raw := AsList(restricted);
        canonical := [];
        for position in [1..Length(support)] do
            code := raw[position];
            canonical[code] := table[question.keys[support[position]]];
        od;
        if Length(canonical) <> Length(activeClasses) then Error("non-surjective quotient"); fi;
        action := MapOfFinSets(Range(restricted),canonical,range);
        checked := AsList(PreCompose(restricted,action));
        if checked <> AsList(PreCompose(inclusion,target)) then Error("noncommuting map"); fi;
    fi;
    return rec(projection:=answer, witnesses:=witnesses, support:=support, checked:=checked);
end;

FactorOnlyReview := function(question)
    local stream, factor;
    stream := InputTextString(question.text);
    factor := QuotientFactor(stream,Length(question.keys),1);
    CloseStream(stream);
    return factor;
end;

SeparateActionReview := function(question)
    local projection;
    projection := ActionProjection(question.keys,question.reads,question.nexts);
    return rec(projection:=projection, factor:=FactorOnlyReview(question));
end;

VerifyActionReview := function(question)
    local separate, merged, factor, count, classes, table, first, last, position, key,
          records, witness, original, reverse;
    separate := SeparateActionReview(question);
    merged := ObservedActionReview(question);
    if separate.projection <> merged.projection then Error("different projection"); fi;
    factor := separate.factor;
    count := Length(question.keys);
    classes := factor{[4..3+count]};
    original := []; reverse := [];
    if factor[1] <> merged.projection[1] then Error("different image size"); fi;
    for position in [1..count] do
        key := question.keys[position];
        if not IsBound(original[key]) then original[key] := classes[position]; fi;
        if not IsBound(reverse[classes[position]]) then reverse[classes[position]] := key; fi;
        if original[key] <> classes[position] or reverse[classes[position]] <> key then
            Error("different quotient relation");
        fi;
    od;
    if factor[2] = 0 then
        table := factor{[count+4..Length(factor)]};
        if factor[3] <> 0 or merged.projection[4] <> 0 or
           table{classes} <> question.answers or merged.checked <> question.answers then
            Error("different total action");
        fi;
    else
        first := factor[2]; last := factor[3];
        if merged.projection[4] = 0 or classes[first] <> classes[last] or
           question.answers[first] = question.answers[last] then Error("incorrect conflict"); fi;
    fi;
    records := [];
    for key in [1..Length(merged.witnesses)] do
        if IsBound(merged.witnesses[key]) then
            witness := merged.witnesses[key];
            if question.keys[witness[1]] <> key or question.keys[witness[2]] <> key or
               question.answers[witness[1]] = question.answers[witness[2]] then Error("bad pair"); fi;
            Append(records,witness);
        fi;
    od;
    Print("review ", JoinStringsWithSeparator(List(Concatenation(merged.projection,
          [Length(merged.support)],merged.support,merged.checked,records),String)," "),"\n");
end;

ReviewQuestions := function()
    local input, number, count, cases, index, question, start, elapsed,
          round, order, operations, versions;
    versions := [GAPInfo.Version,GAPInfo.PackagesLoaded.cap[2],GAPInfo.PackagesLoaded.finsetsforcap[2]];
    Print("versions ",JoinStringsWithSeparator(versions," "),"\n");
    Print("packages ",JoinStringsWithSeparator(List(SortedList(RecNames(GAPInfo.PackagesLoaded)),
        name->Concatenation(name,"=",GAPInfo.PackagesLoaded.(name)[2]))," "),"\n");
    input := InputTextUser();
    number := ActionRead(input,1)[1];
    cases := [];
    for index in [1..number] do
        count := ActionRead(input,1)[1];
        question := rec(keys:=ActionRead(input,count), reads:=ActionRead(input,count),
                        nexts:=ActionRead(input,count), answers:=ActionRead(input,count));
        question.text := Concatenation(JoinStringsWithSeparator(List(question.keys,String)," "),"\n",
                                    JoinStringsWithSeparator(List(question.answers,String)," "),"\n");
        VerifyActionReview(question);
        Add(cases,question);
    od;
    # 轮换先后顺序，所有数据已驻留内存。包括旧实现的内存文本解析，不含跨进程的读写。
    operations := [SeparateActionReview,ObservedActionReview,FactorOnlyReview];
    for round in [1..6] do
        order := [[1,2,3],[3,2,1],[2,3,1],[1,3,2],[3,1,2],[2,1,3]][round];
        for index in order do
            start := Runtime();
            for question in cases do operations[index](question); od;
            elapsed := Runtime()-start;
            Print("timing ",index," ",elapsed,"\n");
        od;
    od;
    CloseStream(input);
end;
ReviewQuestions();
QUIT_GAP(0);
