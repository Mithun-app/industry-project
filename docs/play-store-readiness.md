# Play Store readiness assessment

## Current state

The repository currently contains a static, sample-data interface and a document extraction library. It does not yet include a working retrieval/chat API, persistent user accounts or audit logs, production authorization, a native Android project, signed Android App Bundle, or a Play Console listing. The sample answer is for interface demonstration and must not be used to direct real maintenance work.

The interface now has a responsive industrial theme, mobile navigation, keyboard focus indicators, a web app manifest, and an offline shell. Photo intake supports camera/gallery selection and local preview, but the `/api/diagnose-image` analysis service is not implemented; no AI diagnosis is produced. Those features help with a browser-installable prototype; they do not make the app Play Store ready.

## Required before a public release

- Implement and secure the backend, document storage, tenant/plant isolation, role checks, audit retention, retrieval quality, and safety review.
- Replace sample-only behavior with the verified API; remove sample answers and clearly separate test data from customer data.
- Package the production web app in a maintained Android wrapper (for example, a Trusted Web Activity or Capacitor) and build a signed Android App Bundle.
- Create Android launcher and Play listing artwork in required raster sizes; the current SVG is a prototype mark only.
- Validate target SDK, permissions, privacy policy, data safety disclosures, account deletion requirements if accounts are offered, accessibility, and Play policy compliance against current Play Console requirements.
- Test on supported Android versions and screen sizes, test offline and network failure paths, and complete a closed testing track before production rollout.
- Supply the publisher's legal entity, support contact, privacy policy URL, screenshots, store description, content rating, and release signing ownership.

No package has been uploaded or published. This assessment is a checklist, not a compliance certification.
