# Human blockers

Consolidated owner inputs. None of these stop code work: contracts, error
states, security and tests are built around them. Do not claim live
certification that has not happened.

| # | Input | Why | Feature blocked | Can still be done | Owner action |
| --- | --- | --- | --- | --- | --- |
| 1 | Google Cloud project + YouTube Data API credentials | read public metadata, later posting | live research beyond the stored key; posting | connectors, quota ledger, error states | create project, enable API, supply key |
| 2 | Google OAuth client (installed-app + web) | real channel connect | verified ownership, native analytics | token model, disconnect, scopes | register OAuth client, supply id/secret |
| 3 | Derived-analytics approval | permitted custom metrics | derived scores | native stats only; derived off by default | apply/record approval if wanted |
| 4 | Test YouTube channel(s) | end-to-end certification | live provider verification | contract tests, recorded fixtures | provide channel + access |
| 5 | Owner footage (English, Urdu, mixed, long stream) | real transcription/clip evaluation | quality verdict, benchmarks | synthetic/unit coverage | drop files into `fixtures/` |
| 6 | Human clip-quality labels | calibrate the rubric | release certification of clips | dev split only | label the certification set |
| 7 | Human script/idea judgments | calibrate opportunity scoring | calibrated verdict bands | unit-tested arithmetic | rate sample ideas |
| 8 | AI provider credit / local Ollama | live AI paths | live idea writing on every page | recorded provider + fallback notices | add key or run `make setup-engine` |
| 9 | Reddit app credentials | community signals | Reddit connector | YouTube + news | register app |
| 10 | Host + domain | cloud website | deployed site | `docs/deploy-web.md` recipe | provision host/domain |
| 11 | Git remote + safe credential | publish open source | releases | all code and docs | revoke old token, choose remote |
| 12 | Open-source licence decision | licensing | SBOM/release | dependency audit | choose licence (permissive recommended) |
| 13 | Apple signing/notarisation | installable macOS app | certified macOS install | unsigned `.dmg` builds | supply certificate |
| 14 | Windows machine + signing certificate | Windows installer | Windows certification | documented build steps | provide machine/cert |
| 15 | Authorisation to deploy local `main` to the VPS | ship `0098`, the 900 s budget and the park diagnostics | live Discover, reliable research budgeting | everything is committed and unit-verified locally | approve `scripts/deploy-pm2.sh` |
| 16 | Worker pairing against the **VPS** API | the local worker is paired to the local Docker DB, so VPS research runs park forever | live end-to-end research | code, tests, recorded providers | Settings → Devices → connect code, then point the worker at `https://clipdesk.bpulse.dev/api` |

## Evidence still unavailable

Live OAuth, live analytics, live TikTok/Meta, real owner footage through the new
pipeline, human quality verdicts, a hosted deployment, Windows installation.
Each is marked unproven in `BUILD_STATE.md` and must not be described as
production-ready.
