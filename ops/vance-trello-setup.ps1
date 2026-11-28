# Fixture-only gate: no configuration, protected key, client secret, browser or network access.
[Console]::Error.WriteLine('Trello setup is not enabled: independently verified confidential app registration, OAuth endpoint and retention policy are required.')
exit 1
