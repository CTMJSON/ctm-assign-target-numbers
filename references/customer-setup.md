# Customer setup: one CTM account

Use the complete `ctm-assign-target-numbers` folder, including `SKILL.md` and `scripts/ctm_api.py`. Copying only the Markdown is no longer sufficient. The helper requires Python 3.9+ on macOS or Linux and runs locally with Claude Code. It does not depend on a CTM MCP connector.

## Choose a path first

**Already have an approved credential method?** Use Path A below and skip the guided file setup. **Need storage?** Use Path B. Keep one source for the entire run; a failure never triggers automatic fallback.

## Path A: Existing credential provider

Reuse your existing method to inject these values into each helper process:

- `CTM_ACCOUNT_ID`: numeric account ID.
- `CTM_REGION`: `US`, `CA`, or `E164`.
- Either `CTM_API_KEY` plus `CTM_API_SECRET`, or `CTM_AUTHORIZATION` containing the complete `Basic <base64(key:secret)>` header.

Supply exactly one authentication representation. Remove unused variables rather than leaving them empty. A bare key or base64 token alone is not accepted. The complete Basic header is validated and preserved without double encoding.

```bash
python3 scripts/ctm_api.py --credentials-source env check
```

Run that through your existing provider or from an environment it has prepared. Use the same provider and flag for every `list`, `show`, and `add` call. If desired, add `--account-id YOUR_ACCOUNT_ID` before the subcommand to reject a mismatched source account before network access.

The helper never reads or writes its local credential file in environment mode. No new setup, duplicated storage, or migration is required. If your provider uses different names, have your existing wrapper map them internally. Do not pass secret values in command arguments, print them, or paste them into Claude. Only share non-secret provider invocation details with Claude.

The helper does not automatically read Keychain, arbitrary dotenv files, or MCP credentials. A documented adapter must deliver the variables. If no suitable adapter exists, arrange one through your normal process; do not guess provider commands or bypass an access denial.

The environment belongs to the helper's process. An export in another terminal will not update an already-running Claude session. Use the provider on each call or start Claude from its prepared environment. Confirm the selected account with the read-only check before asking for a change.

## Path B: Guided local credential file

The numbered steps below apply only to Path B. Environment mode users can proceed to “Use the skill,” keeping the environment-source flag on every helper invocation.

## 1. Have the credentials ready

Obtain the CTM account ID, API key, and API secret for the account you will manage from your CTM administrator. Use credentials scoped to that account when available. A successful read check does not establish write permission.

Use the separate API key and API secret values. Do not paste a `Basic ...` header, base64 token, or a label such as `ctm_12345` into the API key prompt. Never send credentials in the Claude conversation.

## 2. Run setup yourself

Open a terminal in the downloaded or installed skill folder. Run:

```bash
python3 scripts/ctm_api.py setup --account-id YOUR_ACCOUNT_ID --region US
```

Replace `YOUR_ACCOUNT_ID` with your numeric account ID. Choose `US` or `CA` for national NANP phone numbers; choose `E164` to require explicitly international phone input.

The script asks for the API key and API secret using hidden prompts. The characters will not appear while you type or paste. Press Enter after each value. Do not put secrets in command-line arguments.

Setup creates exactly this file for your current OS user:

```text
~/.config/ctm-target-numbers/config.json
```

The stored schema is:

```json
{
  "account_id": "YOUR_ACCOUNT_ID",
  "region": "US",
  "api_key": "YOUR_API_KEY",
  "api_secret": "YOUR_API_SECRET"
}
```

This example documents the schema; use setup to create the actual file and set its permissions. It is a local plaintext credential file, protected by directory mode 700 and file mode 600. It is not encrypted. Use this approach only if your organization's credential-storage policy permits it. The file lives outside the skill/project folder. Never commit, upload, or attach it.

## 3. Check the connection

From the same folder and OS account, run:

```bash
python3 scripts/ctm_api.py check
```

Success returns `status: "ready"`, your account ID, region, and read-access verification. It never returns credentials. Setup alone does not verify API access, and check does not modify tracking numbers or test write permissions.

The helper reads the file on every run. No exported environment variables, Keychain labels, MCP configuration, or app restart is needed. If Claude Code runs in a container or remote environment, setup must run in that same environment; it cannot automatically read a file saved on another machine.

## 4. Use the skill

For Path A, tell Claude to use your documented existing provider and `--credentials-source env` on every call, without running setup. For Path B, use the default file source.

Example prompt with fictional phone numbers:

> Use ctm-assign-target-numbers to add target (301) 555-0199 to tracking number (410) 555-0123 in my configured account. Verify the saved association.

For a preview, add “dry run only.” This adds a DNI target association; it does not set a call-forwarding destination. Existing targets are preserved.

Claude Code needs permission to run the helper and connect to `api.calltrackingmetrics.com`. Follow your normal approval process for these actions. If access is denied, do not disable safeguards or switch to another secret store to work around the denial.

## Troubleshooting

| Result | Next step |
| --- | --- |
| Not configured | Path A: check the provider supplies all required variables. Path B: run setup under the same OS user/environment used by Claude Code. |
| Account mismatch | Check the requested account ID. The helper will not switch accounts automatically. |
| HTTP 401 or 403 | Verify the key/secret and account permissions with your CTM administrator. Run setup again to replace incorrect credentials. |
| Mode/ownership error | Ensure the file belongs to your OS user and has mode 600; rerun setup if needed. |
| Python too old or unavailable | Install an organization-approved Python 3.9+ runtime. |
| Permission policy blocks execution | Have the required helper/network access approved through your normal policy. |
| Check works but write is rejected | Confirm the credential has permission to add target associations. |

For Path A, replace credentials in your existing provider; this skill stores no copy. For Path B, to replace credentials, rerun setup and confirm replacement in your terminal. Do not change the account simply to bypass a mismatch. To remove the stored credentials, delete this exact config file yourself; deleting the skill folder alone does not remove it.
