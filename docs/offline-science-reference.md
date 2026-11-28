# Optional offline science references

VANCE has a deliberately small, versioned educational reference library for
normal owner offline Studio sessions. Ask **List saved science references** or
**Show me the saved science reference on sky color**. This is an explicit
lookup, not a replacement for ordinary model dialogue. The pack contains
seven topics: sky color, sunsets, seasons, floating ice, Moon phases,
gravity and neutron stars. Each topic supplies two short paraphrased facts.

| Topic | Reviewed public source |
| --- | --- |
| Sky color and sunsets | [NASA Space Place: Why Is the Sky Blue?](https://spaceplace.nasa.gov/blue-sky/en/) |
| Seasons | [NASA Space Place: What Causes the Seasons?](https://spaceplace.nasa.gov/seasons/en/) |
| Floating ice | [USGS Water Science School: Water Density](https://www.usgs.gov/water-science-school/science/water-density) |
| Moon phases | [NASA Science: Top Moon Questions](https://science.nasa.gov/moon/top-moon-questions/) |
| Gravity | [NASA Space Place: What Is Gravity?](https://spaceplace.nasa.gov/what-is-gravity/en/) |
| Neutron stars | [NASA Science: Stars](https://science.nasa.gov/exoplanets/stars/) |

Reviewed November 28, 2026; pack version `vance-offline-science-reference-v1`.
Unknown or stale lookups do not assert facts. Source receipts contain the
exact reviewed date, publisher and fixed URL; individual sources are not
retrieved at runtime. The lookup expires after 365 days of review age,
subject to a valid session clock. No user/provider data, model call or
external action is required. Current observations, live information,
ordinary questions, compound requests and Company dialogue remain separate.
This is educational background only, not flight, dive, medical or mission
guidance.

The previous rejected concise native-model study remains rejected. A saved
reference does not demonstrate improved model knowledge or conversational
quality, and additional scientific research is not implied by the small pack.

## Acceptance evidence (Nov 28)

- `test_pilot_offline_science_reference` and
  `test_pilot_offline_reference_projection`: 11 passing tests, including
  actual offline owner host with all seven exact receipts, two ordinary
  model-path controls, Company isolation, zero tasks/schedules, and no network.
- `ops/test_offline_reference_sources.mjs`: V8 source-renderer contract
  including exact per-version source allowlists, wrong-version/source,
  stale, missing, malformed and scope/mute/hidden retirement cases.
- `ops/test_voice_studio_offline_reference.py --science --source-details
  --out .vance/studio-science-reference-20261128`: actual disposable Chrome
  and normal host with 14 reference receipt rows (43–90 ms browser send to
  reply, text-only fixtures), source link details, stale lookup, index,
  model-route controls, Stop, hidden, private Company, priority mute and
  End. Exact two ordinary model fixture calls; zero provider/task/schedule
  effects. Chrome job active 19→0; actual expanded desktop screenshot
  inspected. No physical audio, native model quality or owner listening.
