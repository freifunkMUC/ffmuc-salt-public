#!/bin/sh
# Closes BOSH sessions whose held requests have all finished, once seen so for MIN_AGE seconds (state lives in the
# prosody process). Temporary workaround until mod_bosh drops finished requests from session.requests. Prints counts only.
# usage: prosody-bosh-cleanup [CONFIG...]   (default: /etc/prosody*/prosody.cfg.lua)
MIN_AGE=${BOSH_CLEANUP_MIN_AGE:-600}
[ $# -gt 0 ] || set -- /etc/prosody/prosody.cfg.lua /etc/prosody-v*/prosody.cfg.lua
LUA='> local m=require"prosody.core.modulemanager".get_module("*","bosh"); if m then local now=os.time(); local seen=prosody.bosh_cleanup_seen or {}; local keep,todo={},{}; for sid,s in pairs(m.module:shared("sessions")) do local all=#s.requests>0; for _,r in ipairs(s.requests) do if not r.finished then all=false end end; if all then keep[sid]=seen[sid] or now; if now-keep[sid]>='"$MIN_AGE"' then todo[#todo+1]=s end end end; for _,s in ipairs(todo) do keep[s.sid]=nil; s:close() end; prosody.bosh_cleanup_seen=keep; local c=0; for _ in pairs(keep) do c=c+1 end; print("BOSHCLEAN closed="..#todo.." pending="..c) end'
rc=0
for cfg in "$@"; do
	[ -r "$cfg" ] || continue
	out=$(echo "$LUA" | timeout 30 prosodyctl --config "$cfg" shell 2>&1) || rc=1
	res=$(echo "$out" | sed -n 's/^.*BOSHCLEAN //p' | tail -n 1)
	echo "$cfg: ${res:-no result}"
done
exit $rc
