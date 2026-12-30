<?php
// Behind HAProxy (webfrontend03-06, same addresses as set_real_ip_from in nginx.conf); mounted over config/.
$CONFIG = [
  'overwriteprotocol' => 'https',
  'trusted_proxies' => ['10.8.0.29', '10.8.0.30', '10.8.0.39', '10.8.0.40'],
];
