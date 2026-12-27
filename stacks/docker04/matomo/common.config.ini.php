; Mounted as config/common.config.ini.php: settings below config.ini.php, which wins.
; Non-secret hardening only. Salt and database password stay in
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
; No mail: no reports are scheduled and logins come from Keycloak. To send again, restore [mail].
emails_enabled = 0
