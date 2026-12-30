<?php
// Instance defaults, mounted over config/; they override config.php.
$CONFIG = [
  'maintenance_window_start' => 3,  // heavy background jobs run 03:00-07:00 UTC
  'default_phone_region' => 'DE',
  'upgrade.disable-web' => true,  // updates come with the image
  'simpleSignUpLink.shown' => false,
  'serverid' => 1,  // one PHP server; do not change once set
];
