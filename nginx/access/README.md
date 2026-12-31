# Cloudflare Access at the origin

## Control who can sign in

Configure a self-hosted Access application on the proxied HTTPS hostname.
Use the path `cat-feeder` so the parent and its children share one policy.
Check for more specific applications and public path exceptions before
relying on inheritance. Leave unrelated paths on the host unchanged.

Enable only Google for this application. Use an Allow policy with **Include
→ Emails** and enter each permitted address individually. Manage membership
in Cloudflare. For urgent removal, revoke the user's active Access sessions
as well. Keep the OAuth client secret in the provider configuration.

## Verify requests at nginx

The [nginx location](access.conf) uses an internal `auth_request` over a
Unix socket. It sends the `Cf-Access-Jwt-Assertion` header to the
[verifier](main.go) without the request body. The verifier checks the
RS256 signature, the configured team issuer, the application's audience
and the expiration time. It downloads public keys at startup and refreshes
them hourly. Cloudflare evaluates the email policy at sign-in. The local
check validates the token offline, so protect it like a password.

nginx removes cookies and the assertion before forwarding requests to the
daemon. Missing or invalid tokens return 403. If the verifier is unavailable,
nginx returns a server error and does not forward the request. The
[systemd unit](catfeeder-access.service) runs the verifier under a dynamic
account separate from the web daemon. The socket mode is `0660` and its
directory mode is `0750`. Both use the nginx worker group `http`. The
installer checks for a 403 response as the nginx worker user `http`.
Other unprivileged users should get a socket permission error.

## Install or update

Run from the repository root with Go, Bash, curl and sudo. The installer
expects nginx with the HTTP auth request module and the existing feeder
location shown in [install.sh](install.sh) or its installed include.
For another deployment, first review the issuer in `main.go` and the
allowed browser origin in `catfeeder/app.py`. Check the worker user and
group before installing on a distribution with different nginx defaults.

```sh
bash nginx/access/install.sh
```

At the prompt, enter the **Application Audience (AUD) Tag** from the
application's **Edit → Additional settings** in Cloudflare Zero Trust.
The installer writes it to `/etc/catfeeder-access.env`, starts the verifier,
checks that it rejects an anonymous request, backs up `nginx.conf`, installs
the location include and runs `nginx -t` before reloading nginx.

## Check without dispensing food

On the origin host, set `FEEDER_HOST` to the public hostname without a
scheme or path. Run these checks without cookies or redirect following.
Only HTTP status codes are printed.

```sh
url="https://${FEEDER_HOST:?Set FEEDER_HOST}/cat-feeder/times"
curl -q -sS --noproxy '*' --resolve "$FEEDER_HOST:443:127.0.0.1" -o /dev/null -w 'origin %{http_code}\n' "$url"
curl -q -sS -o /dev/null -w 'public %{http_code}\n' "$url"
```

Expect **403** at the origin and **302** to the Access login flow on the
public route. In a browser, confirm an allowed account can view the history
and an unlisted account cannot. Avoid sharing redirect URLs or raw logs.

## Recover access

- **403 after login** — Check the allowlist, issuer, system clock and AUD.
  If the Access application was recreated, update `ACCESS_AUD` in
  `/etc/catfeeder-access.env` and restart `catfeeder-access.service`.
- **Server error** — Check `systemctl status catfeeder-access nginx catfeeder`
  and inspect `journalctl -u catfeeder-access -n 20` locally. Verify that
  the verifier can reach the team's HTTPS public key endpoint.
- **Rollback** — Restore a known working verifier and matching nginx include.
  The installer backs up the main nginx configuration only. Restoring a
  pre-Access configuration would remove origin protection.
