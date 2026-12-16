# OpenAI GPTs / Assistants + skillab-hub

1. Export a skill: `skillab-hub convert pdf-tools --to openai --out .` → `pdf-tools.openai.json`.
   POST its `assistant` object to the Assistants API, or paste `instructions` into a GPT
   (GPT instructions are capped at 8,000 characters; the converter warns). Bundled files are embedded
   under `skillab.files`; upload them yourself. Scripts are not executed.
2. Let a GPT call the hub (Actions): run `skillab-hub serve --token SECRET`, expose it through an HTTPS
   tunnel you control, and import [openapi.json](openapi.json) with Bearer auth. Change the `servers` URL
   to your tunnel. Untested against the live GPT builder.
