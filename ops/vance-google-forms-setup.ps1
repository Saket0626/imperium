# Fixture-only gate: no config, key, browser, or network access.
[Console]::Error.WriteLine('Forms setup is not enabled: verified transient host, provider policy, separate desktop registration and consent are required.')
exit 1
