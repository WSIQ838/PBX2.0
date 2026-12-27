#!/bin/sh
set -eu
bind="${SIP_BIND:-127.0.0.1}"
# Validate as a specific non-wildcard IPv4 address, not an injected config line.
printf '%s\n' "$bind" | awk -F. 'NF != 4 {exit 1} { for(i=1;i<=4;i++) if($i !~ /^[0-9]+$/ || $i>255) exit 1; if($0=="0.0.0.0") exit 1 } END {if(NR!=1) exit 1}'
test -r /generated/current/pjsip.conf
test -r /generated/current/extensions.conf
cat > /etc/asterisk/pjsip.conf <<EOF
[pbx2-udp]
type=transport
protocol=udp
bind=$bind:5060

#include /generated/current/pjsip.conf
EOF
cat > /etc/asterisk/extensions.conf <<'EOF'
[general]
static=yes
writeprotect=yes

#include /generated/current/extensions.conf
EOF
cat > /etc/asterisk/rtp.conf <<'EOF'
[general]
rtpstart=10000
rtpend=10100
EOF
cat > /etc/asterisk/manager.conf <<'EOF'
[general]
enabled=no
EOF
cat > /etc/asterisk/http.conf <<'EOF'
[general]
enabled=no
EOF
cat > /etc/asterisk/modules.conf <<'EOF'
[modules]
autoload=yes
noload => chan_sip.so
noload => chan_iax2.so
noload => res_ari.so
noload => res_pjsip_transport_websocket.so
EOF
exec asterisk -f -vv
