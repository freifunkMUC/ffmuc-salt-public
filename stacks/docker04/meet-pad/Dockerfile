# Etherpad plus the local expiry plugin (ep_ffmuc_expire), installed at build time.
FROM etherpad/etherpad:3.3.24@sha256:6292d5a7a19d713eddfba62da999c901147653355606c2044622174f172d2bc8
USER root
COPY ep_ffmuc_expire /opt/etherpad-lite/local_plugins/ep_ffmuc_expire
RUN cd /opt/etherpad-lite && pnpm run plugins i --path /opt/etherpad-lite/local_plugins/ep_ffmuc_expire \
 && chown -R etherpad:root /opt/etherpad-lite/local_plugins /opt/etherpad-lite/src/node_modules/ep_ffmuc_expire
USER etherpad
