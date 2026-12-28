# Security

Pring holds the whereabouts of a family, so reports about security problems come before everything else.

## Reporting a problem

Report it privately: [open a security advisory](https://github.com/gigabytegrove/pring-location/security/advisories/new). Please don't open a public issue for something that isn't fixed yet.

Useful to include: the version (**Settings, Server**), what someone could do with it, and the steps to get there. Leave out real names, addresses, tokens and positions.

## Supported versions

Only the newest version gets fixes. `./update.sh` brings the server up to date, and phones follow by themselves.

## What Pring does

- Only hashes of passwords, sign-ins and connection codes are stored. Two-step sign-in is available for everyone.
- Phones and Home Assistant have their own keys, which can be withdrawn one by one and never carry admin rights.
- Phones accept a new version only if it is signed with your own server's key.
- The server limits password guesses, request sizes, reports per phone and open connections, and checks each nightly backup before it replaces an old one.
- Admins are told about a new Home Assistant connection and a failed backup. Everyone is told when their account is used in a new browser or moves to another phone.

## What it leaves to you

- Backups and the database are not encrypted. Keep them, and `signing/`, where only you can read them.
- Use https with a reverse proxy, or a VPN. See "Keeping strangers out" in the README.
