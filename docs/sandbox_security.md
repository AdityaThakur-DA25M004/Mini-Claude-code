# Sandbox Security Model

The sandbox is designed for running generated Python snippets with a bounded
blast radius. It is a development sandbox, not a perfect isolation boundary.

## Prevents

- Network access when Docker mode is used with `network_disabled=True`.
- Long-running snippets through a hard timeout.
- Large memory use through Docker memory limits.
- Persistent filesystem writes through temporary directories and read-only root filesystems.

## Does Not Fully Prevent

- Kernel-level container escape vulnerabilities.
- Resource attacks that stay within configured limits.
- Unsafe execution when Docker is unavailable and subprocess fallback is used.

## Mitigations

- Prefer rootless Docker in production demos.
- Keep `sandbox/seccomp_profile.json` restrictive.
- Run untrusted code only in disposable environments.
- Treat subprocess fallback as local development convenience, not production security.
