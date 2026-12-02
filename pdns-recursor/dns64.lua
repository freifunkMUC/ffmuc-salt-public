-- Salt managed (pdns-recursor/init.sls): DNS64 recursor instance and main instance on Parker gateways
-- DNS64 policy for pdns-recursor (>= 5.x), use WITH recursor.dns64_prefix: 64:ff9b::/96.
-- Built-in synthesis stays; postresolve drops synthesized (or real) AAAA in 64:ff9b::/96 whose
-- embedded IPv4 is not global unicast (RFC 6052 3.1), PTR for the prefix is mapped via preresolve.
local WKP_PREFIX = "64:ff9b::"
local PTR_SUFFIX = "0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.b.9.f.f.4.6.0.0.ip6.arpa."

-- {network, prefixlen}: IPv4 that must never be embedded (RFC 6052 3.1, IANA special-purpose registry)
local nonglobal = {
  {"0.0.0.0",8}, {"10.0.0.0",8}, {"100.64.0.0",10}, {"127.0.0.0",8}, {"169.254.0.0",16},
  {"172.16.0.0",12}, {"192.0.0.0",24}, {"192.0.2.0",24}, {"192.88.99.0",24}, {"192.168.0.0",16},
  {"198.18.0.0",15}, {"198.51.100.0",24}, {"203.0.113.0",24}, {"224.0.0.0",4}, {"240.0.0.0",4},
}
local function v4num(a, b, c, d) return ((a * 256 + b) * 256 + c) * 256 + d end
local nets = {}
for _, n in ipairs(nonglobal) do
  local a, b, c, d = n[1]:match("^(%d+)%.(%d+)%.(%d+)%.(%d+)$")
  nets[#nets + 1] = { v4num(tonumber(a), tonumber(b), tonumber(c), tonumber(d)), 2 ^ (32 - n[2]) }
end

local function is_global(num)
  -- 192.0.0.170/171 (NAT64 discovery, RFC 7050 / 8880) are the only allowed 192.0.0.0/24 members
  if num == v4num(192,0,0,170) or num == v4num(192,0,0,171) then return true end
  for _, n in ipairs(nets) do
    if num >= n[1] and num < n[1] + n[2] then return false end
  end
  return true
end

-- embedded IPv4 as number if addr is inside 64:ff9b::/96, else nil
local function embedded(addr)
  local head, tail = addr:lower():match("^(.-)::(.*)$")
  local g = {}
  if head then
    local h, t = {}, {}
    for x in head:gmatch("[^:]+") do h[#h + 1] = x end
    for x in tail:gmatch("[^:]+") do t[#t + 1] = x end
    for i = 1, #h do g[i] = h[i] end
    for i = #h + 1, 8 - #t do g[i] = "0" end
    for i = 1, #t do g[8 - #t + i] = t[i] end
  else
    for x in addr:gmatch("[^:]+") do g[#g + 1] = x end
  end
  if #g ~= 8 then return nil end
  local v = {}
  for i = 1, 8 do v[i] = tonumber(g[i], 16); if not v[i] then return nil end end
  if v[1] ~= 0x64 or v[2] ~= 0xff9b or v[3] + v[4] + v[5] + v[6] ~= 0 then return nil end
  return v[7] * 65536 + v[8]
end

function postresolve(dq)
  if dq.qtype ~= pdns.AAAA then return false end
  local recs, out, dropped = dq:getRecords(), {}, false
  for _, r in ipairs(recs) do
    local keep = true
    if r.type == pdns.AAAA then
      local e = embedded(r:getContent())
      if e and not is_global(e) then keep = false; dropped = true end
    end
    if keep then out[#out + 1] = r end
  end
  if dropped then dq:setRecords(out) end   -- empty answer = NODATA, like a name without AAAA
  return dropped
end

function preresolve(dq)
  if dq.qtype ~= pdns.PTR then return false end
  local n = dq.qname:toString():lower()
  if #n ~= #PTR_SUFFIX + 16 or n:sub(17) ~= PTR_SUFFIX then return false end
  local nib = {}
  for x in n:sub(1, 16):gmatch("(%x)%.") do nib[#nib + 1] = x end
  if #nib ~= 8 then return false end
  local hex = nib[8]..nib[7]..nib[6]..nib[5]..nib[4]..nib[3]..nib[2]..nib[1]
  local e = tonumber(hex, 16)
  if not is_global(e) then
    dq.rcode = pdns.NXDOMAIN
    return true
  end
  dq.followupFunction = "getFakePTRRecords"
  dq.followupName = dq.qname
  dq.followupPrefix = WKP_PREFIX
  return true
end
