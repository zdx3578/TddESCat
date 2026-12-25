# The public observation table is rectangular. Unknown entries are not false.
if LoadPackage("FinSetsForCAP",false) <> true then Error("FinSetsForCAP required"); fi;
if LoadPackage("CompilerForCAP",false) <> true then Error("CompilerForCAP required"); fi;
SetPrintFormattingStatus("*stdout*",false);

ReadPair:=function(stream)
    local line,values;
    line:=ReadLine(stream);
    if line=fail then Error("short input"); fi;
    values:=List(SplitString(line,""," \t\r\n"),Int);
    if Length(values)<>2 or fail in values then Error("invalid integer pair"); fi;
    return values;
end;
RequireCheck:=function(test)
    if not test then Error("failed check"); fi;
end;
CheckMenu:=function(stream)
    local sizes,states,commands,product,parts,rows,count,truth,indices,
          facts,index,kept,changed,both,indicators,combined,packed,unpacked,
          expanded,identity,projection,naturality,forward,backward,classes,tree,subobjects,compiled,extracted;
    sizes:=ReadPair(stream);
    RequireCheck(Minimum(sizes)>0);
    states:=FinSet1(sizes[1]); commands:=FinSet1(sizes[2]);
    count:=Product(sizes);
    rows:=List([1..count],index->ReadPair(stream));
    RequireCheck(IsSubset([0,1],Set(Concatenation(rows))));
    product:=DirectProduct([states,commands]);
    parts:=List([1,2],index->AsList(ProjectionInFactorOfDirectProduct([states,commands],index)));
    indices:=List([1..count],index->(parts[1][index]-1)*sizes[2]+parts[2][index]);
    RequireCheck(Set(indices)=[1..count]);
    facts:=rows{indices};
    kept:=Filtered([1..count],index->facts[index][1]=1);
    changed:=Filtered([1..count],index->facts[index][2]=1);
    both:=Intersection(kept,changed);
    subobjects:=List([kept,changed,both],subset->
        MapOfFinSets(FinSet1(Length(subset)),subset,product));
    indicators:=List(subobjects,ClassifyingMorphismOfSubobject);
    truth:=SubobjectClassifier(SkeletalFinSets1);
    RequireCheck(truth=FinSet1(2));
    combined:=PreCompose(UniversalMorphismIntoDirectProduct(indicators{[1,2]}),
                         TruthMorphismOfAnd(SkeletalFinSets1));
    RequireCheck(combined=indicators[3]);
    packed:=DirectProductToExponentialLeftAdjunctMorphism(states,commands,combined);
    RequireCheck(Source(packed)=states and Range(packed)=ExponentialOnObjects(commands,truth));
    RequireCheck(PowerObject(commands)=Range(packed) and Range(packed)=FinSet1(2^sizes[2]));
    unpacked:=ExponentialToDirectProductLeftAdjunctMorphism(commands,truth,packed);
    RequireCheck(unpacked=combined);
    extracted:=AsList(SubobjectOfClassifyingMorphism(unpacked));
    RequireCheck(Set(extracted)=both and Length(extracted)=Length(both));
    classes:=Set(AsList(packed));
    Print("states ",sizes[1]," commands ",sizes[2]," pairs ",count,"\n");
    Print("retained ",Length(kept)," changed ",Length(changed)," both ",Length(both),"\n");
    Print("power_object_size ",2^sizes[2]," observed_masks ",Length(classes),
          " empty_masks ",Number([1..sizes[1]],index->not [1,1] in rows{[(index-1)*sizes[2]+1..index*sizes[2]]}),"\n");
    Print("adjunction_roundtrip ",Length(AsList(unpacked))," extracted_pairs ",Length(extracted),"\n");

    # Product with a fixed command set. Forgetting the command is natural.
    expanded:=CapFunctor("AttachCommands",SkeletalFinSets1,SkeletalFinSets1);
    AddObjectFunction(expanded,object->DirectProduct([object,commands]));
    AddMorphismFunction(expanded,function(source,arrow,target)
        return DirectProductFunctorial([arrow,IdentityMorphism(commands)]);
    end);
    identity:=IdentityFunctor(SkeletalFinSets1);
    projection:=NaturalTransformation("ForgetCommands",expanded,identity);
    AddNaturalTransformationFunction(projection,function(source,object,target)
        return ProjectionInFactorOfDirectProduct([object,commands],1);
    end);
    naturality:=function(arrow)
        forward:=PreCompose(ApplyFunctor(expanded,arrow),ApplyNaturalTransformation(projection,Range(arrow)));
        backward:=PreCompose(ApplyNaturalTransformation(projection,Source(arrow)),ApplyFunctor(identity,arrow));
        RequireCheck(forward=backward);
        return Length(AsList(forward));
    end;
    Print("projection_naturality_entries ",naturality(packed),"\n");
    tree:=CapJitCompiledCAPOperationAsEnhancedSyntaxTree(SkeletalFinSets1,"ClassifyingMorphismOfSubobject");
    RequireCheck(IsRecord(tree));
    Print("classifier_compiler_tree ",IsRecord(tree),"\n");
    compiled:=CapJitCompiledFunction(function(category,inclusion)
        return ClassifyingMorphismOfSubobject(category,inclusion);
    end,SkeletalFinSets1,["category","morphism"],"morphism");
    RequireCheck(List(subobjects,inclusion->compiled(SkeletalFinSets1,inclusion))=indicators);
    Print("compiled_classifiers_verified ",Length(indicators),"\n");
end;
CheckMenu(InputTextUser());
QUIT;
