-- wgkex MQTT ACL for VerneMQ (vmq_diversity). Same rules as the former EMQX acl.conf:
-- per-user rules, ${c} = the client's own client id, everything else is denied.
-- vmq_passwd still authenticates; vmq_acl must be off.

local R = {
  ["wgkex-broker"] = {
    pub = {"wireguard/+/+", "wireguard-worker/+/+/remove", "wireguard-worker/+/rebalance",
           "wireguard-broker/+/assignment", "parker/wireguard/+", "wireguard-broker/+/ipam"},
    sub = {"wireguard-metrics/#", "wireguard-worker/+/status", "wireguard-worker/+/+/data",
           "wireguard-broker/+/assignment", "parker/wireguard-worker/+/status",
           "parker/wireguard-worker/+/data", "parker/wireguard-worker/+/handshake",
           "parker/wireguard-metrics/+/connected_peers", "wireguard-broker/+/ipam"},
  },
  -- gateways; the client id is the worker's hostname
  ["wgkex-worker"] = {
    pub = {"wireguard-worker/${c}/status", "wireguard-worker/${c}/+/data",
           "wireguard-metrics/+/${c}/connected_peers",
           "parker/wireguard-worker/${c}/status", "parker/wireguard-worker/${c}/data",
           "parker/wireguard-worker/${c}/handshake", "parker/wireguard-metrics/${c}/connected_peers"},
    sub = {"wireguard/+/${c}", "wireguard/+/all", "wireguard-worker/${c}/+/remove",
           "wireguard-worker/${c}/rebalance", "wireguard-worker/+/+/data",
           "parker/wireguard/${c}", "parker/wireguard/all"},
  },
  -- Parker pilot (pgw01)
  ["parker"] = {
    pub = {"parker/#", "wireguard-broker/pgw01/status"},
    sub = {"parker/#", "wireguard-worker/+/status", "wireguard-worker/+/+/data",
           "wireguard-metrics/+/+/connected_peers", "wireguard-broker/+/status"},
  },
}

local function split(s)
  local t, i = {}, 1
  while true do
    local j = string.find(s, "/", i, true)
    if j == nil then t[#t + 1] = string.sub(s, i); return t end
    t[#t + 1] = string.sub(s, i, j - 1)
    i = j + 1
  end
end

-- true if every topic matched by filter s is also matched by rule r
local function covers(r, s)
  for i = 1, #r do
    if r[i] == "#" then return true end
    if s[i] == nil or s[i] == "#" then return false end
    if r[i] ~= "+" and r[i] ~= s[i] then return false end
  end
  return #s == #r
end

local function allowed(ev, op, topic)
  local u = R[ev.username]
  if u == nil or ev.mountpoint ~= "" then return false end
  local c = ev.client_id or ""
  -- ${c} rules only for a plain client id (/ + # would widen them); the broker
  -- connects without one and gets a random anon-... id that may contain /
  local plain = c ~= "" and not string.find(c, "[/+#]")
  local s = split(topic)
  for _, rule in ipairs(u[op]) do
    if string.find(rule, "${c}", 1, true) then
      if plain then rule = string.gsub(rule, "%${c}", function() return c end) else rule = nil end
    end
    if rule and covers(split(rule), s) then return true end
  end
  return false
end

local function on_publish(pub)
  return allowed(pub, "pub", pub.topic)
end

-- denies only the topics that are not allowed (QoS 0x80), like EMQX;
-- v3 hooks take the topic list itself, v5 hooks a {topics = ...} modifier
local function filter(sub)
  local out, bad = {}, 0
  for i, t in ipairs(sub.topics) do
    if allowed(sub, "sub", t[1]) then out[i] = t else out[i] = {t[1], 128}; bad = bad + 1 end
  end
  if bad == 0 then return true end
  if bad == #out then return false end
  return out
end

local function on_subscribe(sub) return filter(sub) end

local function on_subscribe_m5(sub)
  local r = filter(sub)
  if type(r) == "table" then return {topics = r} end
  return r
end

hooks = {
  auth_on_publish = on_publish,
  auth_on_publish_m5 = on_publish,
  auth_on_subscribe = on_subscribe,
  auth_on_subscribe_m5 = on_subscribe_m5,
}
