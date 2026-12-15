# Threat model

Scope includes local media, identities, worker IPC, models, caches, export and optional providers. Assets include biometric images, reconstructed identities, consent records, API keys and provenance. Treat local files, model cards, archive entries and worker messages as untrusted.

Trust boundaries run from the UI into the supervisor, from the supervisor into isolated workers and asset storage, and from the optional provider broker to the network. Validate all requests at each boundary. Give workers scoped inputs and staging locations. Keep credentials in the broker and OS keychain. Reject unknown message versions and unauthorized paths before starting work.

| Threat | Mitigation and validation gate |
| --- | --- |
| Unauthorized identity use | Bind scoped consent to subject and job, deny missing or revoked consent, require explicit subject selection and visible disclosure. Test denial and revocation in Stages 07, 08 and 35. |
| Malicious media or archive | Enforce size, duration and decompression limits, isolate decoding, reject traversal and symlinks, stage writes atomically. Test malformed inputs and archive limits in Stages 18 and 31. |
| Model supply-chain attack | Quarantine unknown assets, verify signed manifests and hashes, prefer safe tensor formats, forbid remote code and unsafe deserialization. Test tampering in Stages 02 and 03. |
| IPC impersonation or injection | Prefer local pipes with OS access controls or per-session authenticated loopback. Bound and validate messages, negotiate versions, reject unauthorized operations. Test invalid messages in Stage 04. |
| Privacy leak | Default offline, explicit per-job upload consent, keychain credentials, redact logs, no telemetry, restrict cache access. Verify offline network silence and redaction in Stage 35. |
| Identity drift or wrong person | Lock target selection, gate uncertain frames, protect other people and foreground pixels, review cuts and contact. Test in Stages 19, 23 and 28. |
| Resource exhaustion | Limit queues and memory, check disk space, cancel safely and recover atomic checkpoints. Fault-inject in Stage 34. |
| Provenance removal or misleading output | Visible generated-media disclosure by default, provenance manifest and signing where supported. Do not promise tamper-proof media. Verify in Stage 35. |

Residual risks include uncertain unseen anatomy, imperfect consent verification, malicious local administrators and stripped metadata. Review these risks before release. Do not process nonconsensual intimate content or deceptive impersonation.
