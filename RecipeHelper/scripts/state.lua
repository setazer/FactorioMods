-- Per-player picker state and the entity binding lifetime.

local machine = require("scripts.machine")

local function get_state(player)
    storage.players = storage.players or {}
    local state = storage.players[player.index]
    if not state then
        state = {
            quality = "normal",
            search = "",
            search_open = false,
            open = false,
            had_recipe = false,
            entity = nil,
            -- Last selected recipe group per machine prototype name, like the
            -- vanilla picker (states from older saves get it lazily).
            groups = {},
        }
        storage.players[player.index] = state
    end
    return state
end

-- Remember enough about the bound entity to find its replacement later.
-- Ghosts are consumed when bots construct them: the ghost dies, the built
-- entity takes its place (same prototype name and position).
local function bind_entity(state, entity)
    state.entity = entity
    if entity.valid then
        state.entity_signature = {
            surface = entity.surface,
            name = entity.type == "entity-ghost" and entity.ghost_name or entity.name,
            position = entity.position,
        }
    end
end

-- The GUI's entity may have been replaced while its window stayed open:
-- bots construct a ghost -> the game silently swaps the window to the real
-- entity (no on_gui_opened) and the ghost dies. Rebind to the actually
-- opened entity; the built-entity event handlers cover the detached case
-- (no open window) by matching the recorded ghost signature.
local function resolve_entity(player)
    local state = get_state(player)
    local entity = state.entity
    if entity and entity.valid then
        return entity
    end
    local opened = player.opened
    if opened and opened.valid and machine.machine_gui_type(opened) then
        bind_entity(state, opened)
        state.had_recipe = opened.get_recipe() ~= nil
        return opened
    end
    return nil
end

return {
    get_state = get_state,
    bind_entity = bind_entity,
    resolve_entity = resolve_entity,
}
