# CTM Target Number Assignment for Claude Code

Use ordinary phone numbers to add an existing **DNI target number** to an existing CTM tracking number. The skill resolves the API IDs, adds the association, and verifies the saved result.

**This does not change call-forwarding destinations.** Existing target associations are preserved. Missing target records are not created automatically.

This guide is for a customer using **one CTM account** with **local Claude Code on macOS or Linux**.

## 1. Gather what you need

Have these ready:

- Claude Code installed and signed in.
- Python **3.9 or newer** and Git.
- Your numeric CTM account ID.
- Your CTM **API key** and **API secret**, supplied by your CTM administrator.
- Permission to read tracking/target numbers and add target associations.

Check the installed tools in your terminal:

```bash
python3 --version
git --version
claude --version
```

If a tool is missing, install it through your organization's approved process before continuing.

Use the separate key and secret values. A label such as `ctm_12345`, a pre-encoded token, or a complete `Basic ...` header is not the API key expected by setup.

## 2. Install the complete skill folder

Run these commands **in your terminal**, not in the Claude conversation:

```bash
mkdir -p "$HOME/.claude/skills"
git clone https://github.com/CTMJSON/ctm-assign-target-numbers.git "$HOME/.claude/skills/ctm-assign-target-numbers"
cd "$HOME/.claude/skills/ctm-assign-target-numbers"
```

This installs the skill in Claude Code's personal skills directory. Keep the entire folder: the Markdown instructions depend on the bundled Python helper.

If Git says the destination already exists, do not delete or overwrite it. If it is an existing clone of this repository, use the update instructions below.

Confirm that the helper is available:

```bash
python3 scripts/ctm_api.py --help
```

You should see the commands `setup`, `check`, `list`, `show`, and `add`.

## 3. Store your credentials once

From the skill folder, run:

```bash
python3 scripts/ctm_api.py setup --account-id YOUR_ACCOUNT_ID --region US
```

Replace `YOUR_ACCOUNT_ID` with your numeric CTM account ID before running the command. Choose the region that matches your input:

| Region | Phone-number input |
| --- | --- |
| `US` | US/NANP numbers, including ordinary ten-digit formatting |
| `CA` | Canadian/NANP numbers, including ordinary ten-digit formatting |
| `E164` | Explicit international numbers, including `+` and country calling code |

Setup asks for two values:

```text
CTM API key (hidden):
CTM API secret (hidden):
```

Type or paste each value at its prompt and press Enter. **Nothing appears while entering the credentials; this is expected.**

Do not paste credentials into Claude, include them in command-line arguments, or add them to the repository.

The helper saves them for the current OS user at:

```text
~/.config/ctm-target-numbers/config.json
```

This is a **plaintext local credential file**, not an encrypted vault. Setup sets owner-only permissions: 700 on its directory and 600 on the file. Use this storage method only if your organization's policy permits it. Never share or upload this file.

Setup reports `"status": "configured"`. That means the file was saved; it does not yet mean the API connection works.

## 4. Check the connection

In the same terminal, run:

```bash
python3 scripts/ctm_api.py check
```

A successful response resembles this example:

```json
{
  "status": "ready",
  "account_id": "12345",
  "region": "US",
  "read_access_verified": true,
  "write_access_verified": false
}
```

Your actual account ID will appear instead of the example.

Confirm that it is the account you intend to manage. The check only reads tracking and target inventories. It does not modify numbers or prove write permission.

The helper reads its config file on every run. **No environment exports, Keychain labels, MCP configuration, or app restart are needed after credential setup.**

Setup and Claude Code must run as the **same OS user in the same environment**. A container or remote session cannot automatically read a config file created on your laptop.

## 5. Open Claude Code and run a dry run

Open Claude Code in your normal working directory. You can launch it from a terminal with:

```bash
claude
```

In the Claude conversation, invoke the skill:

```text
/ctm-assign-target-numbers
```

Then ask for a preview using your actual numbers:

```text
Dry run only: resolve tracking number YOUR_TRACKING_NUMBER and target number YOUR_TARGET_NUMBER in my configured account. Show the planned association without making changes.
```

Replace both placeholders with phone numbers. Do not use API IDs; finding those is the skill's job.

The preview should show the configured account, matched numbers, resolved IDs, and whether the association is ready or already present. If either number is missing or ambiguous, correct the input before applying it.

Claude Code may ask to run the helper or access `api.calltrackingmetrics.com`. Follow your organization's normal approval process. If a security policy blocks access, resolve the permission with your administrator rather than disabling safeguards or switching credential stores.

## 6. Apply the association

After reviewing the dry run, tell Claude:

```text
Add that target to the tracking number and verify the saved association.
```

For later requests, you can provide the complete instruction directly:

```text
Use ctm-assign-target-numbers to add target YOUR_TARGET_NUMBER to tracking number YOUR_TRACKING_NUMBER in my configured account. Verify the saved association.
```

A successful result confirms that the association was added and read back. If it already exists, the helper skips the write.

**Verification covers the saved CTM association.** It does not confirm that DNI rules have finished publishing or that your website is swapping numbers correctly. Website testing is a separate step.

## 7. Process several mappings

Provide a CSV or paste a table with these columns:

```csv
account_id,tracking_number,target_number
```

Use your configured account ID on every row. Keep phone numbers as text so spreadsheet software does not remove `+` signs or leading zeros.

Ask Claude:

```text
Use ctm-assign-target-numbers to dry-run the attached mappings. Show unresolved rows and do not make changes.
```

After reviewing the results, explicitly request the additions. If some rows remain unresolved, specify whether to apply only the valid rows. The skill otherwise holds the batch until those issues are resolved.

All rows must use the same configured account. This version does not switch accounts.

## Troubleshooting

| Problem | What to do |
| --- | --- |
| `python3`, `git`, or `claude` is not found | Install the missing tool through your approved process. Python must be 3.9+. |
| Claude does not recognize the skill | Confirm `~/.claude/skills/ctm-assign-target-numbers/SKILL.md` exists, including the helper folder. Start a new Claude Code session if the installed skill is not yet listed. |
| `scripts/ctm_api.py` cannot be found | Run `cd "$HOME/.claude/skills/ctm-assign-target-numbers"` before the terminal commands. |
| “CTM is not configured” | Run setup under the same OS user and on the same machine/container where the helper runs. |
| Setup refuses to run interactively | Run it yourself in a terminal, not through an assistant tool or piped input. |
| Account mismatch | Correct the account in the request. The helper rejects mismatches before making API requests. |
| HTTP 401 or 403 | Check the separate API key/secret and account permissions with your CTM administrator. Replace incorrect credentials by rerunning setup. |
| Config permission/ownership error | Have the file ownership corrected for your OS user and ensure file mode 600, or rerun setup. Do not print the file contents while troubleshooting. |
| Check passes but the update fails | The credential may have read access without permission to add associations. Review the returned error with your administrator. |
| No matching target or tracking number | Confirm both records already exist in the configured account and check the full phone numbers/country context. |
| `unknown_outcome` or `not_verified` after a write | Stop and inspect the saved association before retrying. A failed response alone does not prove no change occurred. |
| Claude tries Keychain or a CTM MCP connector | Tell it to follow this skill's bundled `scripts/ctm_api.py` workflow. Those stores are not used by this version. |
| Helper execution or network access is blocked | Obtain the required approval through your normal policy. Do not bypass the block. |

## Update the installed skill

For the Git installation above:

```bash
git -C "$HOME/.claude/skills/ctm-assign-target-numbers" pull --ff-only
```

If Git reports local changes or a conflict, stop and review them rather than discarding them.

Credentials remain in the separate config file. Updating the skill does not require entering them again. After updating, rerun the connection check and a dry run before a live update.

## Replace or remove credentials

To replace the saved credentials, rerun step 3 and confirm replacement at the terminal prompt.

Deleting the skill folder does **not** remove credentials. To remove the stored credentials, delete the exact `~/.config/ctm-target-numbers/config.json` file yourself. Revoke the credential in CTM as well if it should no longer be usable.

## Files and references

- [Skill instructions](SKILL.md)
- [API helper](scripts/ctm_api.py)
- [Credential setup details](references/customer-setup.md)
- [Local tests](tests/test_ctm_api.py)
- [Official Claude Code skills documentation](https://code.claude.com/docs/en/skills)

The helper uses Python's standard library; no `pip install` is required. To run its local tests without calling CTM:

```bash
python3 -m unittest discover -s tests -v
```
