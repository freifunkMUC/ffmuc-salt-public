# Etherpad plus the local expiry plugin (ep_ffmuc_expire), installed at build time.
FROM etherpad/etherpad:3.3.26@sha256:39c2f66575574cb0b75a12b3c00bd22c3e263b06f410011c10865f9f6a831a4d
USER root
COPY ep_ffmuc_expire /opt/etherpad-lite/local_plugins/ep_ffmuc_expire
RUN cd /opt/etherpad-lite && pnpm run plugins i --path /opt/etherpad-lite/local_plugins/ep_ffmuc_expire \
 && chown -R etherpad:root /opt/etherpad-lite/local_plugins /opt/etherpad-lite/src/node_modules/ep_ffmuc_expire
USER etherpad
