#!/bin/sh
# Starts the app. Right after installation the user is in the docker group but
# their desktop session is not yet; `sg` gives the app that group without the
# user having to log out and back in.
APP=/opt/odoo-ai-desktop
export PLAYWRIGHT_BROWSERS_PATH="$APP/browsers"
if id -nG | tr ' ' '\n' | grep -qx docker || ! getent group docker | cut -d: -f4 | tr ',' '\n' | grep -qx "$(id -un)"; then
  exec "$APP/python/bin/python3" -m odoo_ai.app.main "$@"
fi
exec sg docker -c "exec '$APP/python/bin/python3' -m odoo_ai.app.main"
