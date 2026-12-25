# Native finite-set computations. Input rows are integer lists, never evaluated.
if LoadPackage("FinSetsForCAP",false) <> true then Error("FinSetsForCAP required"); fi;
SetPrintFormattingStatus("*stdout*",false);
ReadNumbers := function(stream)
    local line,items;
    line:=ReadLine(stream);
    if line=fail then Error("short input"); fi;
    items:=List(SplitString(line,""," \t\n\r"),Int);
    if fail in items then Error("non-integer input"); fi;
    return items;
end;
PrintList := function(tag,fields)
    local item;
    Print(tag);
    for item in fields do Print(" ",item); od;
    Print("\n");
end;
RequireCheck := function(test)
    if not test then Error("morphism check failed"); fi;
end;
AsMap := function(values,domain)
    return MapOfFinSets(FinSet1(Length(values)),values,domain);
end;
JoinDomains := function(left,right)
    local inclusions,shared,legs,merged,canonical,extensions;
    inclusions:=[left,right];
    shared:=FiberProduct(inclusions);
    legs:=List([1,2],side->ProjectionInFactorOfFiberProduct(inclusions,side));
    RequireCheck(Source(legs[1])=shared and Source(legs[2])=shared);
    merged:=Pushout(legs);
    canonical:=List([1,2],side->InjectionOfCofactorOfPushout(legs,side));
    extensions:=UniversalMorphismFromPushout(legs,inclusions);
    RequireCheck(PreCompose(legs[1],canonical[1])=PreCompose(legs[2],canonical[2]));
    RequireCheck(IsMonomorphism(extensions) and Source(extensions)=merged);
    RequireCheck(List(canonical,inj->PreCompose(inj,extensions))=inclusions);
    return rec(map:=extensions,legs:=legs,overlap:=Length(AsList(legs[1])));
end;
JoinAll := function(parts)
    local result,index;
    result:=parts[1];
    for index in [2..Length(parts)] do result:=JoinDomains(result,parts[index]).map; od;
    return result;
end;
ExtendAction := function(domain,partialAction)
    local empty,context,joined,transform;
    # The common boundary is empty ONLY for a moved support and its disjoint rest.
    empty:=AsMap([],Source(domain));
    RequireCheck(HasPushoutComplement(empty,domain));
    context:=PushoutComplement(empty,domain);
    joined:=JoinDomains(domain,context);
    RequireCheck(joined.overlap=0 and IsIsomorphism(joined.map));
    transform:=UniversalMorphismFromPushout(joined.legs,[partialAction,context]);
    RequireCheck(IsIsomorphism(transform));
    return PreCompose(InverseForMorphisms(joined.map),transform);
end;
# Each chart reads one specific intervention. At a shared site the active chart
# supplies the move; other charts do not assert a conflicting hold.
GlueAction := function(domains,index,localMove)
    local ambient,active,lookup,sections,domain,joined,induced,part,legs,point,chart,shared,inChart;
    ambient:=Range(domains[index]);
    sections:=[];
    for chart in domains do
        lookup:=ShallowCopy(AsList(chart));
        shared:=[domains[index],chart];
        active:=ProjectionInFactorOfFiberProduct(shared,1);
        inChart:=AsList(ProjectionInFactorOfFiberProduct(shared,2));
        for point in [1..Length(inChart)] do
            lookup[inChart[point]]:=AsList(PreCompose(active,localMove))[point];
        od;
        Add(sections,AsMap(lookup,ambient));
    od;
    RequireCheck(sections[index]=localMove);
    domain:=domains[1]; induced:=sections[1];
    for part in [2..Length(domains)] do
        joined:=JoinDomains(domain,domains[part]);
        legs:=joined.legs;
        RequireCheck(PreCompose(legs[1],induced)=PreCompose(legs[2],sections[part]));
        induced:=UniversalMorphismFromPushout(legs,[induced,sections[part]]);
        domain:=joined.map;
    od;
    RequireCheck(IsIsomorphism(domain) and IsIsomorphism(induced));
    induced:=PreCompose(InverseForMorphisms(domain),induced);
    RequireCheck(List(domains,chart->PreCompose(chart,induced))=sections);
    RequireCheck(induced=ExtendAction(domains[index],localMove));
    return induced;
end;
Disagreement := function(left,right)
    local embedding;
    embedding:=EmbeddingOfEqualizer([left,right]);
    return Difference([1..Length(AsList(left))],AsList(embedding));
end;
RunAudit := function(stream)
    local parameters,slots,arity,count,colors,positions,pixels,order,domains,memberDomains,
        source,destination,operator,operators,role,owner,owners,roles,expanded,globalMap,
        memberMoves,memberMove,first,second,merged,disagreements,others,boundary,context,
        members,rows,proposal,transform,forward,reverse,reading,index,emitted,destinations,
        ordering,slotCharts,pixelCharts,sourceIndex,checks;
    parameters:=ReadNumbers(stream);
    slots:=parameters[1]; arity:=parameters[2]; count:=parameters[3];
    colors:=FinSet1(parameters[4]);
    positions:=FinSet1(slots);
    pixels:=FinSet1(slots*arity);
    order:=[1..count];
    domains:=[]; memberDomains:=[]; operators:=[]; memberMoves:=[]; destinations:=[];
    expanded:=function(values)
        return Concatenation(List(values,point->[(point-1)*arity+1..point*arity]));
    end;
    owners:=List([0..slots*arity-1],entry->QuoInt(entry,arity)+1);
    roles:=List([0..slots*arity-1],entry->RemInt(entry,arity)+1);
    owner:=AsMap(owners,positions); role:=AsMap(roles,FinSet1(arity));
    for index in order do
        source:=ReadNumbers(stream); destination:=ReadNumbers(stream);
        RequireCheck(Set(source)=Set(destination) and IsSet(source));
        Add(domains,AsMap(source,positions));
        Add(memberDomains,AsMap(expanded(source),pixels));
        Add(destinations,destination);
    od;
    for index in order do
        destination:=destinations[index];
        operator:=GlueAction(domains,index,AsMap(destination,positions));
        memberMove:=GlueAction(memberDomains,index,AsMap(expanded(destination),pixels));
        RequireCheck(PreCompose(memberMove,owner)=PreCompose(owner,operator));
        RequireCheck(PreCompose(memberMove,role)=role);
        Add(operators,operator); Add(memberMoves,memberMove);
        PrintList("move",Concatenation([index],AsList(operator)));
    od;
    PrintList("commuting_squares",[Length(order)*2]);
    # Exhaustive reordering audit on this small example, not a production scheduler.
    checks:=0;
    for ordering in PermutationsList(order) do
        slotCharts:=domains{ordering};
        pixelCharts:=memberDomains{ordering};
        for index in order do
            sourceIndex:=Position(ordering,index);
            destination:=destinations[index];
            RequireCheck(GlueAction(slotCharts,sourceIndex,AsMap(destination,positions))=operators[index]);
            RequireCheck(GlueAction(pixelCharts,sourceIndex,AsMap(expanded(destination),pixels))=memberMoves[index]);
            checks:=checks+2;
        od;
    od;
    PrintList("ordering_checks",[checks]);
    globalMap:=JoinAll(domains); members:=JoinAll(memberDomains);
    RequireCheck(IsIsomorphism(globalMap) and IsIsomorphism(members));
    PrintList("union",[Length(AsList(globalMap)),Length(AsList(members))]);
    for index in order do
        others:=JoinAll(domains{Difference(order,[index])});
        boundary:=JoinDomains(domains[index],others);
        RequireCheck(HasPushoutComplement(boundary.legs[1],domains[index]));
        context:=PushoutComplement(boundary.legs[1],domains[index]);
        RequireCheck(Set(AsList(context))=Set(AsList(others)));
        RequireCheck(IsIsomorphism(JoinDomains(domains[index],context).map));
        PrintList("context",[index,boundary.overlap,Length(AsList(context))]);
    od;
    for first in order do
        for second in [first+1..count] do
            merged:=JoinDomains(domains[first],domains[second]);
            source:=PreCompose(merged.legs[1],domains[first]);
            destination:=PreCompose(merged.legs[2],domains[second]);
            RequireCheck(source=destination);
            disagreements:=Disagreement(PreCompose(source,operators[first]),
                                         PreCompose(destination,operators[second]));
            PrintList("conflicts",Concatenation([first,second,merged.overlap],
                                                 AsList(source){disagreements}));
            forward:=PreCompose(operators[first],operators[second]);
            reverse:=PreCompose(operators[second],operators[first]);
            PrintList("commutator",Concatenation([first,second],Disagreement(forward,reverse)));
        od;
    od;
    rows:=ReadNumbers(stream)[1];
    for index in [1..rows] do
        proposal:=ReadNumbers(stream);
        transform:=IdentityMorphism(pixels);
        for operator in proposal do transform:=PreCompose(transform,memberMoves[operator]); od;
        reading:=AsMap(ReadNumbers(stream),colors);
        RequireCheck(Source(reading)=pixels);
        emitted:=PreCompose(InverseForMorphisms(transform),reading);
        PrintList("prediction",AsList(emitted));
    od;
end;
RunAudit(InputTextUser());
QUIT;
