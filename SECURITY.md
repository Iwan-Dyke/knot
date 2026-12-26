# Reporting a security issue

Treat a possible disclosure of notes, unauthorised change to a dataset, bypass
of an MCP grant or execution of untrusted content as a security issue. Please
keep the details out of public issues, pull requests and CI logs.

## Contact the maintainers

1. On the [repository Security tab](https://github.com/Iwan-Dyke/knot/security),
   use **Report a vulnerability** if GitHub offers it.
2. If that option is unavailable, open a [public issue](https://github.com/Iwan-Dyke/knot/issues/new)
   titled **Private security contact requested**. Include only a request for a
   private channel. Wait for one before sending any technical details.

In private, include the affected commit or version, platform, steps using invented
data, expected permissions and observed impact. Mention any workaround you tested.
If you can safely reproduce it on the current `main` branch, include that result.
Please coordinate disclosure with the maintainers while they investigate.

Keep real notes, access grants, session URLs, tokens, full exports and identifying
paths out of reports, including private ones. If a credential was exposed, revoke
it at the provider. Stop a local editing server if its session URL was exposed.

## Protect your data

- An offline HTML snapshot includes the exported content. Filters only change
  what appears on screen. Inspect the underlying data before sharing an export.
- Keep your dataset and backups outside the application checkout. Review the
  destination before using Git synchronisation.
- Run the [local app](docs/viewer.md#open-knot) on a trusted machine. Anyone
  who can open its private session URL can edit notes and save review decisions.
  Stop the server when you finish.
- Give [MCP clients](docs/mcp.md) only the access they need. Treat content
  retrieved from a note as data, even when it contains instructions.
