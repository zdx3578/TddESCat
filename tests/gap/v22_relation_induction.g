# Read only pre-issue requests. All carriers here use ordinary finite sets.
if LoadPackage("FinSetsForCAP") <> true then Error("missing FinSetsForCAP"); fi;
Read("gap/ActionCognition/gap/FiniteActions.gd");;
Read("gap/ActionCognition/gap/FiniteActions.gi");;
Read("gap/ActionCognition/gap/MemberQuotients.gi");;
ACRequireMemberQuotient();;
SizeScreen([4096,24]);;
Print("NATIVE ",GAPInfo.Version," ", PackageInfo("CAP")[1].Version," ",
      PackageInfo("FinSetsForCAP")[1].Version,"\n");
relationChecks := [0,0,0,0];;

RelationMapping := function(domain, images, target)
    return MapOfFinSets(domain,List([1..Length(images)],i->[AsList(domain)[i],images[i]]),target);
end;;

RelationValue := function(term, source, target)
    if term=1 then return target; fi;
    if term=2 then return target-source; fi;
    if term=3 then return target+source; fi;
    Error("unknown term");
end;;

# Independently derive the quotient and check the proposed equation parameters.
RelationExecute := function(program, evidence, points)
    local term, values, observed, pairs, keys, projection, images, family, section,
          factor, scores, shift, candidate, cost, results, source, output,
          columns, expression, best, pos, row, distance;
    term:=program[1]; values:=program[2];
    observed:=List(evidence,e->RelationValue(term,e[1],e[2]));
    if Set(observed)<>values or Length(values)<>Minimum(List([1..3],
        code->Length(Set(evidence,e->RelationValue(code,e[1],e[2]))))) then
        Error("not minimal on the observed relation");
    fi;
    keys:=List(observed,t->Position(values,t));
    # Generate each equivalence class by a star. A section and the
    # equality of kernels witness a quotient without enumerating all maps.
    pairs:=List(Filtered([1..Length(keys)],i->Position(keys,keys[i])<>i),
                      i->[Position(keys,keys[i]),i]);
    projection:=List(keys,k->Position(Set(List(keys,j->Position(keys,j))),Position(keys,k)));
    if Length(keys)<=4 and ACMemberQuotient(Length(keys),pairs,[]).projection<>projection then
        Error("coequalizer disagrees with the fibre partition");
    fi;
    images:=RelationMapping(FinSet([1..Length(keys)]),keys,FinSet([1..Length(values)]));
    family:=RelationMapping(Source(images),projection,FinSet(Set(projection)));
    section:=RelationMapping(Range(family),List(AsList(Range(family)),k->Position(projection,k)),Source(family));
    if PreCompose(section,family)<>IdentityMorphism(Range(family)) then Error("not onto"); fi;
    factor:=PreCompose(section,images);
    if Length(keys)<=4 and Colift(family,images)<>factor then Error("wrong colift"); fi;
    if PreCompose(family,factor)<>images then Error("invalid quotient factor"); fi;
    relationChecks[2]:=relationChecks[2]+1;
    if Length(values)>1 then
        columns:=List(evidence,e->RelationValue(program[3],e[1],e[2]));
        if [Sum(columns),Length(columns)]<>program{[4,5]} then
            columns:=Set(Concatenation(List(evidence,e->e[1]),List(evidence,e->e[2])));
            if program[3]<>1 or [Sum(columns),Length(columns)]<>program{[4,5]} then
                Error("score not from evidence");
            fi;
        fi;
    fi;
    results:=[];
    for source in points do
        scores:=[];
        for shift in values do
            if term=1 then candidate:=shift;
            elif term=2 then candidate:=source+shift;
            else candidate:=shift-source; fi;
            cost:=0;
            if Length(values)>1 then
                expression:=RelationValue(program[3],source,candidate);
                # A second numerical algorithm: direct sum over pairs.
                for row in columns do
                    distance:=row-expression;
                    cost:=cost+Sum(distance,x->x*x);
                od;
            fi;
            Add(scores,[cost,candidate]);
        od;
        best:=Minimum(List(scores,s->s[1]));
        pos:=Filtered(scores,s->s[1]=best);
        if Length(pos)<>1 then Error("not a unique comparison"); fi;
        Add(results,[source,pos[1][2]]);
    od;
    return results;
end;;

RelationMap := function(graph, evidence)
    local points, domain, ranks, arrow, sub, included, known, indices;
    points:=List(graph,e->e[1]);
    if points<>Set(points) then Error("graph is not functional"); fi;
    domain:=FinSet([1..Length(points)]);
    ranks:=List(graph,e->Position(points,e[2]));
    if fail in ranks then Error("not closed"); fi;
    arrow:=RelationMapping(domain,ranks,domain);
    indices:=List(evidence,e->Position(points,e[1]));
    sub:=FinSet([1..Length(indices)]);
    included:=RelationMapping(sub,indices,domain);
    known:=RelationMapping(sub,List(evidence,e->Position(points,e[2])),domain);
    if PreCompose(included,arrow)<>known then Error("not an extension"); fi;
    if Length(Set(evidence,e->e[2]))=Length(evidence) and Length(Set(ranks))<>Length(points) then
        Error("lost a distinction");
    fi;
    relationChecks[3]:=relationChecks[3]+1;
    return arrow;
end;;

RelationPath := function(maps, word)
    local result, step;
    result:=IdentityMorphism(Source(maps[1]));
    for step in word do result:=PreCompose(result,maps[step+1]); od;
    return result;
end;;

ObservedPath := function(edges, word, start)
    local point, step, row;
    point:=start;
    for step in word do
        row:=First(edges[step+1],e->e[1]=point);
        if row=fail then return fail; fi;
        point:=row[2];
    od;
    return point;
end;;

RelationLaw := function(edges, law)
    local point, left, right, witnesses;
    witnesses:=[];
    for point in Set(Concatenation(List(edges[1],e->e[1]),List(edges[2],e->e[1]))) do
        left:=ObservedPath(edges,law[1],point);
        right:=ObservedPath(edges,law[2],point);
        if left<>fail and right<>fail then
            if left<>right then Error("contradictory path"); fi;
            Add(witnesses,point);
        fi;
    od;
    if Length(witnesses)<2 or witnesses<>law[3] then Error("wrong evidence"); fi;
end;;

RelationUnique := function(values)
    if Length(values)=1 then return values[1]; fi;
    return [];
end;;

CertifyRelation := function(index, request)
    local evidence, query, programs, graphs, peers, constant, differences, codes, targets,
          values, accepted, graph, objects, arrow, maps, other, ok, peer, success,
          law, answer, verified, supported, candidate, position, matched;
    evidence:=request[1]; query:=request[2]; programs:=request[3]; graphs:=request[4]; peers:=request[5];
    differences:=List(evidence,e->e[2]-e[1]);
    codes:=Set(differences);
    # Non-descent already follows by restriction to two disagreeing rows.
    if Length(codes)<2 then Error("constant data"); fi;
    constant:=RelationMapping(FinSet([1,2]),[1,1],FinSet([1]));
    targets:=RelationMapping(Source(constant),List(codes{[1,2]},x->Position(codes,x)),FinSet([1,2]));
    if Length(codes)<2 or IsColiftable(constant,targets) then Error("missing conflict"); fi;
    relationChecks[1]:=relationChecks[1]+1;
    values:=[]; accepted:=[]; verified:=[];
    for peer in peers do
        for law in peer[3] do RelationLaw([evidence,peer[1]],law); od;
    od;
    for graph in graphs do
        objects:=List(graph,e->e[1]);
        arrow:=RelationMap(graph,evidence);
        matched:=false;
        for candidate in programs do
            if RelationExecute(candidate,evidence,objects)=graph then AddSet(verified,candidate); matched:=true; fi;
        od;
        if not matched then
            Error("no generating program");
        fi;
        position:=Position(objects,query);
        if position=fail then Error("missing query"); fi;
        answer:=objects[arrow(position)];
        AddSet(values,answer);
        ok:=not IsEmpty(peers);
        for peer in peers do
            success:=false;
            for other in peer[2] do
                if List(other,e->e[1])<>objects then continue; fi;
                maps:=[arrow,RelationMap(other,peer[1])];
                relationChecks[4]:=relationChecks[4]+1;
                if ForAll(peer[3],law->RelationPath(maps,law[1])=RelationPath(maps,law[2])) then
                    success:=true;
                fi;
            od;
            ok:=ok and success;
        od;
        if ok then AddSet(accepted,answer); fi;
    od;
    if Set(programs)<>verified then Error("unverified generator"); fi;
    Print("REPLY ",[index,RelationUnique(values),RelationUnique(accepted)],"\n");
end;;
