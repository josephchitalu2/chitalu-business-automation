# Security and privacy engineering baseline

This project uses selected European and internationally recognised security
materials as an engineering reference. It is a learning and portfolio project,
not a certified product, legal compliance assessment or attestation.

## Important scope limits

- GDPR applicability depends on the actual controller, processing activity,
  establishment and territorial scope. Referencing GDPR principles here does
  not mean this project or its operator has been assessed as GDPR-compliant.
- NIS2 applies to defined categories of essential and important entities and
  their relevant activities. A personal student repository is not automatically
  within scope. Article 21 themes are used here as a proportionate security
  design checklist, not as a claim of NIS2 compliance.
- ENISA's June 2025 technical implementation guidance is non-binding guidance
  for relevant entities under the NIS2-related implementing framework. It is
  also a useful source of practical evidence and secure-development practices.
- OWASP ASVS 5.0.0 is used as a verification reference for selected web
  application controls. This project has not completed a full ASVS assessment.

## Reference material

1. GDPR Regulation (EU) 2016/679, particularly Article 5 (processing principles),
   Article 25 (data protection by design and by default) and Article 32
   (security of processing):
   https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng
2. NIS2 Directive (EU) 2022/2555, particularly Article 21:
   https://eur-lex.europa.eu/eli/dir/2022/2555/en
3. ENISA, Technical Implementation Guidance on Cybersecurity Risk Management
   Measures, version 1.0, June 2025:
   https://www.enisa.europa.eu/sites/default/files/2025-06/ENISA_Technical_implementation_guidance_on_cybersecurity_risk_management_measures_version_1.0.pdf
4. OWASP Application Security Verification Standard, stable version 5.0.0:
   https://owasp.org/www-project-application-security-verification-standard/

## Controls in the first implemented slice

| Area | Current implementation | Remaining work |
|---|---|---|
| Data minimisation | Customer record stores a name only; no phone, address or identity number is collected. | Define a retention and deletion schedule before real use. |
| Authentication | Users are created by an operator CLI; password hashes are stored, not plaintext passwords. | Add rate limiting, account lockout policy and MFA before production. |
| Session protection | Signed Flask session cookie, HttpOnly, SameSite Strict and Secure in production. | Review deployment proxy and cookie settings before hosting. |
| Request integrity | CSRF token required on authenticated state-changing requests. | Add automated browser-level checks if a browser interface is introduced. |
| Authorisation | Server-side role checks; only admin/manager can create credit sales. | Review every future route and permission transition. |
| Financial integrity | Money is integer ngwee; ledger, cash movement and audit writes share one database transaction. | Add corrections/reversals, cash closing and restore-tested backups. |
| Retry safety | Credit-sale and repayment idempotency keys with request hashes prevent duplicate writes and conflicting retries. | Define key retention and operational cleanup policy. |
| Auditability | Minimal actor/action/entity audit records are written in the same transaction. | Add protected export, retention and review procedures. |
| HTTP hardening | CSP, nosniff, Referrer-Policy, Permissions-Policy and no-store headers. | Add HTTPS deployment checks and a production security review. |
| Test data | Automated tests use fictional customers and synthetic records. | Never commit real customer, staff or financial records. |

## Development and data-handling rules

- Use fictional records for demonstrations and automated tests.
- Do not commit production databases, backups, customer exports, credentials,
  API keys, session secrets or private evidence.
- Keep the SQLite database under the ignored instance directory.
- Store deployment secrets in the deployment platform, never in Git.
- Validate input on the server and use parameterised SQL.
- Do not expose this API directly to the public internet. It is an API-first
  demonstration and has not received an independent penetration test.
- Do not describe the current release as production-ready, GDPR-compliant,
  NIS2-compliant or ASVS-verified.

## Release gate

Before a real business pilot, complete at least: threat modelling; rate limiting
and account abuse controls; MFA or a documented compensating control; retention
and deletion; encrypted, off-device backups with restore tests; dependency and
secret scanning; HTTPS deployment review; access-control tests for every role;
and an independent security review proportionate to the business risk.
