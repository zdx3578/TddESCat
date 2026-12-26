using TddESCat, Test
const RoleKernel=TddESCat.NativeActionCategory
RoleKernel.with_backend(RoleKernel.contract()) do
    include(joinpath(@__DIR__,"v14_role_control.jl"))
end
