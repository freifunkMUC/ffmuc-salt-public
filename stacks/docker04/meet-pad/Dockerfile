# Etherpad plus the local expiry plugin (ep_ffmuc_expire), installed at build time.
FROM etherpad/etherpad:3.3.25@sha256:18352a1d8d3aef4fb2257ef540232730108c65f875cb565728fa24d0e5653165
USER root
COPY ep_ffmuc_expire /opt/etherpad-lite/local_plugins/ep_ffmuc_expire
RUN cd /opt/etherpad-lite && pnpm run plugins i --path /opt/etherpad-lite/local_plugins/ep_ffmuc_expire \
 && chown -R etherpad:root /opt/etherpad-lite/local_plugins /opt/etherpad-lite/src/node_modules/ep_ffmuc_expire
USER etherpad
