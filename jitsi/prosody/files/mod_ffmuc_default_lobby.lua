-- Switch the lobby on in every new room as soon as its first participant
-- has joined, the way a moderator would with the security dialog.
--
-- The moderator can still turn the lobby off again, it is not re-enabled.
-- Rooms with the reserved prefix (see mod_ffmuc_signed_rooms) are skipped.
-- Needs mod_muc_lobby_rooms (global event "create-lobby-room").
--
-- Load on the main VirtualHost:
--   ffmuc_default_lobby_skip_prefix = "r-"

local jid_node = require "util.jid".node;

local util = module:require "util";
local is_admin = util.is_admin;
local is_healthcheck_room = util.is_healthcheck_room;
local process_host_module = util.process_host_module;

local muc_domain = module:get_option_string("main_muc", "conference." .. module.host);
local skip_prefix = module:get_option_string("ffmuc_default_lobby_skip_prefix", "r-");

local measure_enabled = module:measure("lobbies_enabled", "counter");

process_host_module(muc_domain, function(host_module)
    host_module:hook("muc-occupant-joined", function(event)
        local room, occupant = event.room, event.occupant;
        if room._data.ffmuc_default_lobby_done then return; end
        if is_healthcheck_room(room.jid) or is_admin(occupant.bare_jid) then return; end
        -- jicofo, jigasi and friends are no reason to decide anything
        room._data.ffmuc_default_lobby_done = true;
        if skip_prefix ~= "" and jid_node(room.jid):sub(1, #skip_prefix) == skip_prefix then return; end
        if room._data.lobby_disabled or room:get_members_only() then return; end
        prosody.events.fire_event("create-lobby-room", { room = room });
        measure_enabled(1);
        module:log("debug", "lobby switched on for a new room");
    end, -20);
end);
