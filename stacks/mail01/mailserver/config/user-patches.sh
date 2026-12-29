#!/bin/bash
# docker-mailserver runs this file at every start, before the services.

# DMARC/TLS report mailbox: "Unverified" is never read by the parser, keep it 30 days.
printf 'MAILTO=""\n30 3 * * * root doveadm expunge -u dmarc-reports@fnmuc.net mailbox Unverified savedbefore 30d\n' >/etc/cron.d/report-unverified
chmod 0644 /etc/cron.d/report-unverified
