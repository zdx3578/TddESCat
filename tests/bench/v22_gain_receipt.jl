# Convert a paid revision to the logical full-question receipt used by
# the historical replay. Verify it from the original numerical request,
# without importing the production score or the host's alias expansion.
function capture_gain_revision(request,flags,result)
    (;groups,answers,columns,origins)=request
    n=length(groups)
    width=length(columns)
    flags in 0:7 && width>0 && n==length(answers) && all(c->length(c)==n,columns) &&
        sort(unique(origins))==collect(1:width) || error("Malformed gain question")
    projected=flags>=4
    score=projected ? 10 : 7
    length(result)>score && result[3]==width || error("Incomplete gain receipt")
    values=zeros(Int,width)
    for i in 1:n, j in 1:i-1
        groups[i]==groups[j] && answers[i]!=answers[j] || continue
        for (k,col) in pairs(columns)
            values[k]+=col[i]!=col[j]
        end
    end
    best=maximum(values)
    definitions=[i for (i,c) in pairs(origins) if values[c]==best]
    expected=projected ? findall(==(best),values) : definitions
    best>0 && result[score]==best && result[score+1:end]==expected ||
        error("Changed gain score or tied definitions")
    vcat(width,2width+2,best,definitions)
end
