# Publication and merge review (for the owner's decisions)

| | |
|---|---|
| Prepared | 2026-11-26 |
| Reviewed state | `phase9-integration` at `6c48772`, plus the documentation commit that adds this file; `main` at `7e31e75` |
| Decisions | **Owner only.** Nothing here has been done: the repository is still **private**, PR #1 is still a **draft**, nothing is merged |

Three decisions, **independent of each other**:

1. **Merge PR #1** - puts the work on `main`. It does not make anything public.
2. **Repository visibility** - private or public. Possible with or without the merge. If public before the merge,
   visitors see the old `main` unless they open the branch.
3. **Production** - separate again, and **not allowed** (readiness report: NOT READY).

## 1. Option A - public portfolio repository

### 1.1 Review performed (2026-11-26)

| Check | Result |
|---|---|
| Secret scan, full history | Gitleaks 8.30.1 on all refs: **15 commits, 6.83 MB, no leaks**. New harness files: no leaks |
| Private keys | None tracked (`BEGIN ... PRIVATE KEY` search) |
| E-mail addresses in files | Synthetic (`@example.org`, `*.internal`, `*.example.org`) and Sigstore's public signing identity only |
| IP addresses in files | Software version numbers and RFC 5737 documentation ranges (`198.51.100.x`, `203.0.113.x`) only |
| Infrastructure details | Staging/production names are placeholders (`*.example.org`); no real host, domain, account or bucket |
| Screenshots (62 PNG) | Synthetic "Demo Patient" account; readings labelled "Simulated demo data" (sampled visually) |
| Test fixtures and logs | Synthetic data. **Two low-sensitivity items, see 1.2** |
| Disclaimers | README opens with "Not a medical device ... not clinically validated ... No regulatory compliance is claimed"; README status table updated 2026-11-26 (production NOT READY) |
| Third-party licences | 3D models CC BY-SA 4.0 with attribution; UCI HAR excerpts CC BY 4.0; UP-Fall/WISDM not redistributed - [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) |
| Repository description | "local healthcare decision-support demo (synthetic data only, not for real patients)" - accurate |

### 1.2 Items for the owner before going public

| # | Item | Why it matters | Options |
|---|---|---|---|
| P1 | **Commit author e-mail.** All 15 commits carry your personal e-mail address as author/committer | Becomes public with the history | (a) accept; (b) for future commits only, use GitHub's `noreply` address ("Keep my email addresses private"); (c) rewrite history - **destructive**, changes every commit SHA and invalidates the recorded evidence; not recommended |
| P2 | **Windows user name and computer name** in old test logs (`security-reports/stage11/*`, `security-reports/phase8/*junit.xml`: a `C:/Users/...` path and the `hostname` attribute) | Minor information disclosure; not a secret | (a) accept; (b) redact in a new commit (history still contains them; the evidence manifests would need regenerating) |
| P3 | **No licence for HealthMax's own code** | Public without a licence = "all rights reserved": others may view but not reuse | Choose one (e.g. MIT, Apache-2.0) or state "all rights reserved" explicitly. The 3D models stay CC BY-SA 4.0 regardless |
| P4 | **CI artifacts** (SBOMs, Playwright report, kept 90 days) become downloadable by any signed-in GitHub user | They contain synthetic data and dependency lists only | Accept, or shorten retention |
| P5 | **Security documentation** (risk register, E10 record, threat model) becomes public | Shows known weaknesses of a demo that is not deployed anywhere | Usually acceptable for a portfolio demo; reconsider if the code is ever deployed with real data |
| P6 | **Branch protection** (PR1-04) | Becomes available on the free plan once public | Enable it right after publishing: require the 5 CI checks on `main` |

### 1.3 Public-release checklist

- [ ] Decide P1-P5 (above)
- [ ] Merge PR #1 (section 3), so `main` shows the finished work
- [ ] Add the licence chosen in P3 (a new commit, with its own CI run)
- [ ] Re-run Gitleaks on the final `main`
- [ ] Change visibility: Settings -> General -> Danger Zone -> Change visibility -> Public
- [ ] Enable branch protection on `main` (P6)
- [ ] Open the repository in a private browser window: README renders, disclaimers visible, links work

## 2. Option B - keep the repository private

For a resume link without publishing the code:

* [portfolio/healthmax-case-study.md](portfolio/healthmax-case-study.md): sanitized description, technical case
  study, verified metrics, limitations and resume bullets. It contains no secrets, no internal details beyond what is
  in the public README, and no personal data.
* To share it, the owner can create a **separate public** repository or page (e.g. a GitHub profile README or a
  portfolio site) containing that file and a few screenshots from `docs/phase8-screenshots/`, and offer access to
  the private code on request. **No such public link exists yet; this document does not invent one.**
* A private repository link on a resume opens as **404** for everyone except invited collaborators.

## 3. PR #1 merge recommendation

| Check (2026-11-26) | Result |
|---|---|
| State | OPEN, **draft**, base `main` (`7e31e75`), head `phase9-integration` |
| Mergeability | `MERGEABLE`, merge state `CLEAN`; `main` is the merge base, so the merge is conflict-free (fast-forward possible) |
| Size | 10 commits on `6c48772` (343 files, +30,211 / -1,383), plus documentation commits after it |
| CI | All 5 required jobs green on `6c48772` (run 45587503573). **Any later commit must have its own green run before merging** |
| Reviews / comments | None (single-developer project) |
| Secrets / licences | Gitleaks clean on full history; third-party notices in place |

**Recommendation:** merge **after** the head commit's own CI run is green: mark the PR ready for review, then use
"Create a merge commit" (keeps the 10+ individual commits and their CI evidence traceable). Do not squash: the
evidence documents refer to individual commit SHAs. Merging does not deploy anything and does not change
visibility.

**Not done by the developers:** changing draft status, merging, changing visibility. Each needs your explicit
approval.
