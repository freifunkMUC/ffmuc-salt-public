# Jitsi Konfiguration für meet.ffmuc.net

In diesem Ordner haben wir früher unsere salt formulas für jitsi abgelegt.

Da wir von einigen Fällen mitbekommen haben, in denen unsere ehrenamtliche Arbeit genutzt wurde um z.B. ein Business überhaupt erst aufzubauen,
haben wir uns schweren Herzens dazu entschieden unsere Konfigurationen nur noch auf Anfrage herauszugeben.

Wichtig: Wir unterstützen weiterhin gerne bei der Einrichtung eurer Installation.
Wendet euch dazu gerne an die Community in unserem Chat: https://chat.ffmuc.net/freifunk/channels/services-meet

Für nicht-komerzielle oder bildungstechnische Zwecke geben wir den Zugang auch gerne frei.
Um direkten Zugriff auf unsere aktuellen salt formulas zu bekommen wendet euch an meet{ät}ffmuc.net.

Und wie immer: Man kann mit uns reden!
Solltest du Zugriff auf unser Repository haben wollen schildere uns kurz deinen Zweck und wir können einen Weg finden dir den Zugang zu ermöglichen.


docker exec -ti salt-salt-master-1 salt 'jvb*.meet.ffmuc.net' cmd.run 'bash -c "salt-call pkg.version jitsi-videobridge2 2>/dev/null | grep 2.3-215 && /usr/share/jitsi-videobridge/graceful_shutdown.sh >/tmp/graceful_update.log && salt-call state.apply jitsi.videobridge >> /tmp/graceful_update.log"' bg=true

## Meet access logs

HAProxy and Jitsi nginx write the room name to the top-level JSON field
`meet_room` for `meet.ffmuc.net`. The value comes from a room-page path or the
first `room` parameter on a BOSH/XMPP signaling request. A signaling path prefix
is a tenant, not a room. Values keep their URI encoding and letter case.

The field is empty (`""`) for requests without a room, other hosts, assets, and reserve
links or APIs. Invalid values, encoded separators or control bytes, and names
above 256 bytes before URI encoding are not recorded. HAProxy HTTP redirects do
not record a room. URI and message fields stay sanitized. JWTs, other query
parameters, reserve-link secrets, and Referer are not restored.

Any existing extractor that parsed the room from `http_request_uri` or `message`
must change to read `meet_room` directly.
Exact Graylog ingestion and dashboard compatibility have not been verified:
the extractor and dashboard definitions are not in this repository.

Run the offline log tests with HAProxy 3.4 and nginx installed:

```sh
python3 -m unittest discover -s jitsi/tests -v
```