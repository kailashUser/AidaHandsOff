# IT request - read-only access to the AIDA crew test mailbox (Microsoft 365)

**For:** Advantis IT / Microsoft 365 administrators
**Project:** AIDA HandsOff (AIDA X hackathon, proof of concept) - crew change e-mails -> crew job draft
**Mailbox:** `<the AIDA test mailbox address>` (test mailbox only - no other mailbox)

## What AIDA needs

AIDA reads new e-mails in **one test mailbox** so crew change requests can be turned into a draft crew job that a
person reviews and approves. It only **reads**. It does not send, move or delete mail, and it does not read any other mailbox.

## Please set up

1. **App registration** in Entra ID (Azure AD)
   - Name: `AIDA HandsOff - crew mailbox (POC)`
   - Supported account types: *this organisation only*
   - No redirect URI needed (it runs as a background service)

2. **API permission**: Microsoft Graph -> **Application** permission -> `Mail.Read`
   -> **Grant admin consent**

3. **Limit the app to the test mailbox only** (important - without this, `Mail.Read` covers every mailbox).
   Use either option:
   - *RBAC for Applications (recommended by Microsoft):*
     ```powershell
     New-ServicePrincipal -AppId <client-id> -ObjectId <enterprise-app-object-id> -DisplayName "AIDA HandsOff crew mailbox"
     New-ManagementScope -Name "AIDA crew mailbox" -RecipientRestrictionFilter "PrimarySmtpAddress -eq '<mailbox>'"
     New-ManagementRoleAssignment -App <client-id> -Role "Application Mail.Read" -CustomResourceScope "AIDA crew mailbox"
     ```
     (with this option the Entra `Mail.Read` grant in step 2 can be left out)
   - *Application access policy (older method):*
     ```powershell
     New-ApplicationAccessPolicy -AppId <client-id> -PolicyScopeGroupId <mail-enabled-group-containing-the-mailbox> `
       -AccessRight RestrictAccess -Description "AIDA HandsOff - crew test mailbox only"
     Test-ApplicationAccessPolicy -Identity <mailbox> -AppId <client-id>
     ```

4. **Client secret** - expiry 30 to 90 days (POC).

## What to send back

| Item | Example | Where it goes |
|---|---|---|
| Directory (tenant) ID | `xxxxxxxx-xxxx-...` | `.env` on the AIDA machine |
| Application (client) ID | `xxxxxxxx-xxxx-...` | `.env` |
| Client secret **value** | - | **`.env` only.** Please do not e-mail or chat it. Hand it over in person or through the password manager |
| Mailbox address | `aida-crew-test@...` | `.env` |

`.env` entries on the AIDA machine:
```
AIDA_M365_TENANT_ID=
AIDA_M365_CLIENT_ID=
AIDA_M365_CLIENT_SECRET=
AIDA_CREW_MAILBOX=
```

## Security and privacy notes

- Read-only, one test mailbox, secret kept in a local `.env` file (never in code or source control).
- Crew lists are personal data (PDPA). For the hackathon, only **synthetic** crew e-mails are sent to the test mailbox.
- Before Claude (the AI) sees e-mail text, passport numbers, CDC numbers, dates of birth, phone numbers and e-mail
  addresses are replaced with placeholders. The real values stay on the AIDA machine.
- Nothing is written to LogixNS automatically. AIDA produces an upload file for a person to load into the **test** database
  after approval.
- After the hackathon the secret can be deleted and the app registration removed.
