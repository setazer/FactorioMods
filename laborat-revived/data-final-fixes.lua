if mods["BigLab"] or mods["LiquifyScienceandLab"] then
	require("prototypes.big-lab")
end

if mods["space-age"] and data.raw["lab"]["lab"] then
	data.raw["lab"]["lab"].frozen_patch = nil
end
