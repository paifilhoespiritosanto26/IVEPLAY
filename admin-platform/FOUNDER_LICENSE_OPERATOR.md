# Founder PRO permanent license — controlled operator procedure

This is a **manual administrative operation**, not an app endpoint and not a production rollout.

## Preconditions
- The operator must have authorized access to the project and an authenticated **super_admin** session.
- Confirm the PRO installation ID (32 lowercase hex characters) and its exact MAC from the existing device record; do not use a MAC alone.
- Review existing license ownership and any active paid license before attempting a grant.
- Use a secured operator workstation with Application Default Credentials for the intended Firestore project. Do not paste a session token into shell history or chat.
- Review the current CI results on the feature branch before using the command. Do not run against live data until the security review and deployment authorization are complete.

## Preview without writes
From `admin-platform`:

```sh
python founder_license_operator.py --project demo-iveplay --installation-id <32-hex-id> --mac 02:AA:BB:CC:DD:EE
```

This prints the requested operation and exits before creating a Firestore client.

## Explicit execution (only after approval)
Set `IVEPLAY_FOUNDER_OPERATOR_ENABLED=yes` in the operator's environment, then run the command with `--execute`. The program requires an exact typed confirmation and securely prompts for the founder session token. The transactional operation independently validates the session, installation, MAC, ownership, and single-device binding and creates an audit event.

To revoke, use `--revoke --execute` with the same installation ID and MAC. Revocation does not transfer a license to another installation.

## Validation
- Check the device status response for `license_kind=founder_permanent`, `active=true`, `expires_at=null` and `trial_available=false`.
- Verify normal customer trial behavior is unchanged.
- Check the corresponding `founder.license_grant` or `founder.license_revoke` audit event.
- Validate the installed PRO APK on the actual founder device.

**Never enable the emulator-only administrative Flask API on production.**
