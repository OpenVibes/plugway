# Keeping command apps to the internet

**These rules haven't been tried yet.** Read them before you use them, and keep a second way into the server open.

Apps you plug in by command (`npx …`, `uvx …`) are other people's code. They run in the tray, a container without any of
Plugway's data. Programs started there can't reach the server's `127.0.0.1`, but they can reach:

- the internet,
- ports that the server or its other containers open, Plugway's own page included (it still asks for a key),
- other machines on your networks, such as your home network or a VPN.

That is on purpose: some of these apps are meant to talk to something on your home network, so Plugway leaves it open.
If yours only need the internet, the rules below close the rest. They apply to all command apps together.

## The rules

For Linux with Docker's usual iptables firewall. The network has no IPv6, so there are only IPv4 rules. Save this as
`/usr/local/sbin/plugway-tray-firewall` and make it executable (`sudo chmod 755 …`). Running it again changes nothing.

```sh
#!/bin/sh
# Leaves Plugway's tray the internet and DNS, and nothing on private networks or on this machine.
set -eu
BRIDGE=plugway-tray

# Other containers and other machines. Docker has already put the container's address in place of a published port here.
iptables -N PLUGWAY-TRAY 2>/dev/null || iptables -F PLUGWAY-TRAY
iptables -A PLUGWAY-TRAY -p udp --dport 53 -j RETURN
iptables -A PLUGWAY-TRAY -p tcp --dport 53 -j RETURN
for net in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10; do
  iptables -A PLUGWAY-TRAY -d "$net" -j REJECT
done
iptables -C DOCKER-USER -i "$BRIDGE" -j PLUGWAY-TRAY 2>/dev/null || iptables -I DOCKER-USER -i "$BRIDGE" -j PLUGWAY-TRAY

# This machine itself, by any of its addresses.
iptables -N PLUGWAY-HOST 2>/dev/null || iptables -F PLUGWAY-HOST
iptables -A PLUGWAY-HOST -p udp --dport 53 -j RETURN
iptables -A PLUGWAY-HOST -p tcp --dport 53 -j RETURN
iptables -A PLUGWAY-HOST -j REJECT
iptables -C INPUT -i "$BRIDGE" -j PLUGWAY-HOST 2>/dev/null || iptables -I INPUT -i "$BRIDGE" -j PLUGWAY-HOST
```

Rules are gone after a restart of the machine. To have them set each time Docker starts, save this as
`/etc/systemd/system/plugway-tray-firewall.service`:

```ini
[Unit]
Description=Keeps Plugway's tray to the internet
After=docker.service
Requires=docker.service
PartOf=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/plugway-tray-firewall

[Install]
WantedBy=docker.service
```

Then `sudo systemctl daemon-reload && sudo systemctl enable --now plugway-tray-firewall`.

If Plugway ran before its network had this fixed name, make the network again once, in `server/`: `docker compose down && docker
compose up -d`. Your data stays (never add `-v`). `ip link show plugway-tray` shows whether the name is there.

## Good to know

- **DNS** stays open to every address on port 53, because the tray may ask your router directly. To narrow it, add
  `-d <your DNS server>` to the four port 53 rules.
- **One exception**, such as a printer at `192.168.1.20`: add `iptables -A PLUGWAY-TRAY -d 192.168.1.20 -j RETURN` above the `for`.
- **Private networks with public addresses** aren't in the list. Add yours to the `for` line.
- **ufw** can hold the part for this machine instead: `sudo ufw prepend deny in on plugway-tray`, then, so that it ends up above it,
  `sudo ufw prepend allow in on plugway-tray to any port 53`. It doesn't replace the `DOCKER-USER` part: traffic to other
  containers and machines doesn't pass ufw's rules for incoming traffic.
- **Docker with `"firewall-backend": "nftables"`** doesn't use `DOCKER-USER`, so the first part does nothing there.
- Command apps aren't kept apart from each other. They run as one user in one container, so one can read another's
  environment variables, keys included, and could stand in for the tray. No firewall rule changes that: plug in only
  programs you'd trust with the keys of the others.

## Does it hold?

In `server/`, with the rules on. The first must print a status, the second and third must fail at once:

    docker compose exec tray python -c "import urllib.request as u; print(u.urlopen('https://example.com', timeout=5).status)"
    docker compose exec tray python -c "import socket; socket.create_connection(('192.168.1.1', 80), 5)"
    docker compose exec tray python -c "import socket; socket.create_connection(('<this server>', 8640), 5)"

Use an address that answers without the rules, or the second proves nothing.

To undo it: `sudo systemctl disable --now plugway-tray-firewall`, delete the two files, then

    sudo iptables -D DOCKER-USER -i plugway-tray -j PLUGWAY-TRAY
    sudo iptables -D INPUT -i plugway-tray -j PLUGWAY-HOST
    for c in PLUGWAY-TRAY PLUGWAY-HOST; do sudo iptables -F $c; sudo iptables -X $c; done

Docker's own pages: [iptables](https://docs.docker.com/engine/network/firewall-iptables/),
[nftables](https://docs.docker.com/engine/network/firewall-nftables/).
