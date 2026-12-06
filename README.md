# Synthetic media handoff

This example runs a synthetic video fixture on a standard GitHub-hosted Linux runner. It checks the video and writes the result to a separately authorized private GitHub repository. The workflow exports no Actions artifacts or caches. Its only trigger is a manual dispatch on `main`.

Install the fixture in `ly-split-pilot-private-<numeric-id>` and configure the repository, pinned source revision, and repository-scoped access token as the `PILOT_TARGET`, `PILOT_REF`, and `PILOT_TOKEN` Actions secrets. Only use synthetic media and credentials for repositories created specifically for this demonstration.
