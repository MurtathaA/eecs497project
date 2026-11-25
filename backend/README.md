## API conventions

- Request and response bodies are JSON.
- Errors return `{"error": "message"}` with a 4xx status code.
- Unrecognized fields in request bodies are ignored, so the frontend and
  backend can be deployed independently.
- PATCH routes update only the fields sent.