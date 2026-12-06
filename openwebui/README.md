# Open WebUI operator access

The GitOps application deploys Open WebUI to `https://chat.shion1305.com`. The Keycloak Operator creates the dedicated `openwebui` realm and its confidential client. An operator creates members in that realm. Each member connects their own scheduler account to stage changes against LFStaff staging. Applying a proposal requires a scheduler administrator on the versioned review page.

## Bootstrap and rotation

Before syncing the realm and Helm release, provision the following independent random credentials out of band. Store the same value at both destinations within each row.

| Purpose | Kubernetes Secret and key | Other destination |
| --- | --- | --- |
| Open WebUI OIDC login | `openwebui/openwebui-oidc`, key `client-secret` | `keycloak/openwebui-oidc`, key `client-secret`, read by the realm import |
| LFStaff staging MCP client | `openwebui/lfstaff-stg-oauth`, key `client-secret` | `MCP_OPENWEBUI_CLIENT_SECRET` in the event-scheduler GitHub `staging` environment |

Open WebUI reads its signing and OAuth encryption key from `/app/backend/data/.webui_secret_key` on the existing PVC. For an installation being upgraded from the default ephemeral file, preserve its current key at that path with mode 0600 before the first rollout.

Sync Keycloak and wait for the realm import to complete before testing sign-in. The discovery document is `https://keycloak.shion1305.com/realms/openwebui/.well-known/openid-configuration`. Open WebUI uses the authorization code flow with PKCE S256 and the exact callback `https://chat.shion1305.com/oauth/oidc/callback`. The existing local administrator can still sign in during setup.

The realm import runs only on initial creation. For a later OIDC secret rotation, update the existing client in Keycloak, update both Kubernetes copies and roll Open WebUI. When rotating the MCP secret, update its two destinations, deploy the staging Worker and re-register the saved external tool in Open WebUI.

## Connect the staging MCP server

After deploying the scheduler version with Open WebUI client support and syncing Open WebUI, a cluster operator can register the native connection using the backend's static-client discovery and encrypted client record. Run from the repository root. The command reads only the dedicated MCP secret, locks the connections row and appends one entry. A repeat invocation checks the existing registration. It creates no user authorization grants.

```bash
set -o pipefail
kubectl -n openwebui get secret lfstaff-stg-oauth -o go-template='{{index .data "client-secret" | base64decode}}' |
  kubectl -n openwebui exec -i statefulset/openwebui-open-webui -c open-webui -- python -c "$(cat openwebui/register-lfstaff.py)"
```

Open WebUI loads the registered client on demand or on its next startup. Grant access to individual approved operators in Integrations when enrolling them. For manual registration or rotation, use an Open WebUI administrator account to add or edit the **External Tool Server** under **Settings → Integrations**. Open WebUI stores the registered OAuth client in its database. Add this connection alongside the existing postgres-mcp connection.

| Open WebUI setting | Value |
| --- | --- |
| WebUI URL (General settings) | `https://chat.shion1305.com` |
| Type | MCP (Streamable HTTP) |
| Connection ID | `lfstaff-stg` |
| Server URL | `https://stg.lfstaff.shion.dev/mcp` |
| Auth | OAuth 2.1 (Static) |
| OAuth Client ID | `event-scheduler-openwebui` |
| Client secret | Value of `openwebui/lfstaff-stg-oauth`, key `client-secret` |
| Scope | `schedule:stage` |
| OAuth server URL | Leave empty to discover the staging issuer |
| Callback registered by the scheduler | `https://chat.shion1305.com/oauth/clients/mcp:lfstaff-stg/callback` |

Choose **Register Client**, restrict **Access** to the intended operators, then **Save**. On each operator's first use, enable the tool in a chat, sign into the staging scheduler as that person's administrator account, and approve access. Keycloak login to the chat alone does not grant scheduler privileges.

## Enrol an operator and verify

1. In the Keycloak `openwebui` realm, create an enabled user with the operator's email and configure their initial credential through your usual onboarding channel. Self-registration is disabled.
2. Have the operator sign into Open WebUI with Keycloak. Approve their pending account with the ordinary **user** role and grant it access to the staging tool. Existing local accounts are not automatically linked by email.
3. Ask the chat for the event catalog, then stage two adjacent test shifts. Open the returned revision URL and verify the time, venue and assignments before a scheduler administrator applies the proposal.

[Open WebUI MCP documentation](https://docs.openwebui.com/features/extensibility/mcp/)
