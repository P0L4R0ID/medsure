# MedSure frontend

React and Vite interface for the private-hospital bill workflow. See the [project README](../README.md) for backend setup, local OCR requirements, privacy controls, and tests.

```powershell
npm ci
npm run dev
npm run build
```

The one-click synthetic sample does not upload patient data. Real documents go through Upload → Review → Results, and optional cloud letter drafting requires a redacted-payload preview and explicit consent.
