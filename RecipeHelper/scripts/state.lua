-- Per-player picker state and the entity binding lifetime.

local machine = require("scripts.machine")

--- Per-player picker state, persisted in storage.players[player.index].
--- @class RhPlayerState
--- @field quality string QualityID currently selected in the picker.
--- @field search string Lowercase search query ("" = not searching).
--- @field search_open boolean Is the search field popup visible.
--- @field window_open boolean Is the picker panel/window open.
--- @field group string|nil Last selected recipe group name (current session).
--- @field had_recipe boolean Did the bound machine have a recipe at open time
--- (tracks the vanilla-chooser-cleared-recipe transition in on_tick).
--- @field circuit_recipe boolean Was the machine's recipe set from the circuit
--- network on the previous tick (tracks turning the circuit control off with
--- no recipe set: vanilla then opens its picker, which we replace).
--- @field entity LuaEntity|nil Bound machine (real entity or entity-ghost).
--- @field entity_signature {surface: LuaSurface, name: string, position: MapPosition}|nil
--- Snapshot of the bound entity for rebinding after bots replace a ghost
--- (or a rebuilt entity) with the real thing without on_gui_opened.
--- @field groups table<string, string> Machine prototype name -> last selected
--- recipe group name (vanilla picker-like per-machine-type memory).
--- @param player LuaPlayer
--- @return RhPlayerState
local function get_state(player)
    storage.players = storage.players or {}
    local state = storage.players[player.index]
    if not state then
        state = {
            quality = "normal",
            search = "",
            search_open = false,
            window_open = false,
            had_recipe = false,
            circuit_recipe = false,
            entity = nil,
            -- Last selected recipe group per machine prototype name, like the
            -- vanilla picker (states from older saves get it lazily).
            groups = {},
        }
        storage.players[player.index] = state
    end
    return state
end

--- @param state RhPlayerState
--- @param entity LuaEntity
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

--- The GUI's entity may have been replaced while its window stayed open:
--- bots construct a ghost -> the game silently swaps the window to the real
--- entity (no on_gui_opened) and the ghost dies. Rebind to the actually
--- opened entity; the built-entity event handlers cover the detached case
--- (no open window) by matching the recorded ghost signature.
--- @param player LuaPlayer
--- @return LuaEntity|nil Supported machine entity, or nil if none is open.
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
