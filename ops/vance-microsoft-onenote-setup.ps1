# Fixture-only gate: no config, key, browser or network access before host acceptance.
[Console]::Error.WriteLine('OneNote setup is not enabled: verified transient host, Microsoft app and applicable policy are required.')
exit 1
