# Rspamd SENDER_TLD_SOFT: regexp map on the registered domain of the header From (multimap.conf, score 2).
# TLDs high on abuse lists that also carry much legitimate mail; the hard list is local_bl_tld_from.map.inc.
/\.(?:fun|lol|online|shop|site|space|store|website)$/i
