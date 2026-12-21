"""Google sign-in for gdrive, waiting up to two hours."""

import drive
from gdrive import auth
from google_auth_oauthlib.flow import InstalledAppFlow

f = InstalledAppFlow.from_client_secrets_file(
    str(auth.repo_credentials() / "client.json"), auth.SCOPES, autogenerate_code_verifier=True
)
c = f.run_local_server(host="127.0.0.1", port=0, access_type="offline", prompt="consent", timeout_seconds=7000)
assert c.refresh_token
auth.write_secret(auth.repo_credentials() / "token.json", c.to_json())
print("signed in")
