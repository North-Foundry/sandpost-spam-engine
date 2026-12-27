-- Takes the place of the Lua file of rspamd when only the user's rules count.
require "global_functions" ()
config['regexp'] = {}
rspamd_maps = {}
local rspamd_util = require "rspamd_util"
local user_rules = rspamd_util.glob(rspamd_paths['LOCAL_CONFDIR'] .. '/lua.local.d/*.lua') or {}
table.sort(user_rules)
for _, path in ipairs(user_rules) do
  dofile(path)
end
