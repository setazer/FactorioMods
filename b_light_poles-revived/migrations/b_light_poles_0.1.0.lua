local function reapply_research(force, research)
	local tech = force.technologies[research]
	if tech and tech.researched then
		for _, effect in pairs(tech.prototype.effects) do
			if effect.type == "unlock-recipe" and force.recipes[effect.recipe] then
				force.recipes[effect.recipe].enabled = true
			end
		end
	end
end

for _, force in pairs(game.forces) do
	force.reset_technologies()
	force.reset_recipes()
	for _, research in pairs({ "lamp", "optics", "basic-optics" }) do
		reapply_research(force, research)
	end
end
