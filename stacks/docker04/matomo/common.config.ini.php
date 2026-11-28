; Mounted as config/common.config.ini.php: settings below config.ini.php, which wins.
; Non-secret hardening only. Salt, database and [mail] password stay in
; /srv/docker/matomo/config.ini.php on the host.
[General]
enable_installer = 0
enable_marketplace = 0
enable_auto_update = 0
enable_plugin_upload = 0
enable_framed_pages = 0
login_allow_logme = 0
enable_browser_archiving_triggering = 0
browser_archiving_disabled_enforce = 1
noreply_email_address = "no-reply@ffmuc.net"

[mail]
transport = "smtp"
host = "mail01.fnmuc.net"
port = 587
type = "Login"
username = "no-reply@ffmuc.net"
encryption = "tls"
