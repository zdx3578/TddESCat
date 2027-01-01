# Evaluate typed set terms over a genuine finite-set map. Only incidence is sent.
if LoadPackage("FinSetsForCAP", false) <> true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*", false);

RunIncidence := function()
    local channel, category, flags, line, fields, args, op, owners, keys, rows, domain,
          target, projection, parts, sorts, part, sort, input, another, map, image, truth,
          source, selected, section, number, bits, answers;
    category := CategoryOfFiniteSets();
    channel := InputTextUser();
    flags := FinSet(category, [0,1]);
    Print("ready ", GAPInfo.Version, " ", PackageInfo("CAP")[1].Version, " ",
          PackageInfo("FinSetsForCAP")[1].Version, "\n");
    while true do
        line := ReadLine(channel);
        if line = fail then Error("unsealed input"); fi;
        fields := SplitString(line, " \n");
        op := fields[1];
        args := List(fields{[2..Length(fields)]}, Int);
        if op = "done" then
            Print("done\n"); return;
        elif op = "base" then
            owners := args;
            rows := Set(owners);
            if Length(owners)=0 or rows<>[1..Length(rows)] then Error("invalid incidence"); fi;
            keys := [1..Length(owners)];
            domain := FinSet(category, keys);
            target := FinSet(category, rows);
            projection := MapOfFinSets(domain, List(keys, i -> [i,owners[i]]), target);
            parts := []; sorts := [];
            Print("base ", Length(keys), " ", Length(rows), "\n");
        elif op = "total" then
            selected := parts[args[1]];
            if sorts[args[1]] <> "point" or Length(selected)<>Length(rows)
                or Set(selected, i -> projection(i)) <> rows then
                Error("not a total graph");
            fi;
            section := MapOfFinSets(target, List(selected, i -> [projection(i),i]), domain);
            if PreCompose(section,projection) <> IdentityMorphism(target) then
                Error("not a section");
            fi;
            answers := List(rows, i -> section(i));
            Print("total ", JoinStringsWithSeparator(List(answers, String)," "), "\n");
        else
            if op = "slot" then
                if not IsSubset(keys, args) or Length(Set(args))<>Length(rows)
                   or Set(args, i -> projection(i)) <> rows then Error("bad slot"); fi;
                part := Set(args); sort := "point";
            elif op = "image" then
                input := parts[args[1]];
                if sorts[args[1]] <> "point" then Error("image domain"); fi;
                source := FinSet(category, input);
                map := PreCompose(MapOfFinSets(source,List(input,i->[i,i]),domain), projection);
                image := ImageEmbedding(map);
                if PreCompose(CoastrictionToImage(map),image) <> map then Error("bad image"); fi;
                part := Set(AsList(Source(image)), i -> image(i)); sort := "row";
            elif op = "inverse" then
                input := parts[args[1]];
                if sorts[args[1]] <> "row" then Error("inverse domain"); fi;
                truth := MapOfFinSets(target,List(rows,i->[i,Position([false,true],i in input)-1]),flags);
                map := PreCompose(projection,truth);
                part := Filtered(keys,i->map(i)=1); sort := "point";
            elif op="minus" or op="union" then
                input := parts[args[1]]; another := parts[args[2]];
                sort := sorts[args[1]];
                if sort <> sorts[args[2]] then Error("carrier mismatch"); fi;
                if op="minus" then part:=Difference(input,another);
                else part:=Union(input,another); fi;
            else
                Error("unrecognized operation");
            fi;
            Add(parts,part); Add(sorts,sort);
            bits := Sum(part, i -> 2^(i-1));
            number := Length(parts);
            Print(number," ",sort," ",bits,"\n");
        fi;
    od;
end;
RunIncidence();
QUIT_GAP(0);
