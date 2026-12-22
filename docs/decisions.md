# Decisions log

| Date | What happened | What we chose | Why |
|---|---|---|---|
| 22 Dec 2026 | The local Git author name did not match the repo's first commit. | Set name and email for this repo only. Global settings unchanged. | Commits show the right author. |
| 22 Dec 2026 | The repo is public and the discovery note names the client. | Publish it. | The client is fictional (hackathon brief) and the rules require a public repo. |
| 22 Dec 2026 | We had not seen how the TMS really behaves. | Test the sandbox before building the app. | Design on observed behaviour. |
| 22 Dec 2026 | The probe made 25 requests in one 60-second window; our limit was "under 25". Back-to-back runs skipped the wait. | Each run now waits before its first request. | Stay under the limit. The fix has not been rerun. |
| 22 Dec 2026 | The probe log did not hide the street address inside `ADDRESS_UPDATED` timeline text. Only a made-up test address was logged. | Redact that text. | Private data must not reach logs. |
