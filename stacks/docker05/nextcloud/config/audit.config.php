<?php
// Keep admin_audit events: they are level "info", which the log level (2) would drop.
$CONFIG = [
  'logfile_audit' => '/var/www/html/data/audit.log',
  'log.condition' => ['apps' => ['admin_audit']],
];
