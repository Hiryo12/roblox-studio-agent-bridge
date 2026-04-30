# Security Notes

Studio Agent Bridge is a local development tool. It runs an HTTP server on
`127.0.0.1:37641` and a Roblox Studio plugin polls that server for allowlisted
commands.

Use it only on a machine you control. Do not expose the bridge server to the
public internet, a shared network interface, or an untrusted tunneling service.

Browser-originated POST requests are accepted only from loopback origins such as
`localhost` and `127.0.0.1`. Normal CLI requests and Roblox Studio plugin polls
do not use browser origins and continue to work locally.

Destructive commands are intentionally guarded:

- `delete_instance` requires `confirm = "DELETE"`.
- `delete_instances_matching` requires `confirm = "DELETE_MATCHES"`.

The bridge is intended for local Studio automation, script editing, inspection,
play-test control, and project synchronization. Review commands before running
them if they come from another person.
