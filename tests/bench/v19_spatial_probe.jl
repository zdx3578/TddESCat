# The solver sees one public response at a time. The validator owns the API.
using TddESCat

all_levels=length(ARGS)==2 && last(ARGS)=="--all-levels"
game=all_levels ? first(ARGS) : only(ARGS)
TddESCat.run_spatial_session(game,stdin,stdout;all_levels)
