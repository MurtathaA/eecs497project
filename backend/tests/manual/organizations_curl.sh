#!/bin/bash
# Manual API checks for organization routes. Run with the server on port 8000.

URL="http://localhost:8000/api/organizations/"
JSON="Content-Type: application/json"

run() {
  echo "== $1 (expect $2)"
  shift 2
  curl -s -w "\n-> %{http_code}\n\n" "$@"
}

run "Valid org" 201 -X POST "$URL" -H "$JSON" \
  -d '{"name": "Ann Arbor Food Bank", "description": "Weekly pantry", "time_zone": "America/Detroit"}'
run "No description" 201 -X POST "$URL" -H "$JSON" \
  -d '{"name": "No Description Org", "time_zone": "America/Chicago"}'
run "Trimmed name" 201 -X POST "$URL" -H "$JSON" \
  -d '{"name": "  Trimmed Org  ", "time_zone": "America/Detroit"}'
run "Blank name" 400 -X POST "$URL" -H "$JSON" \
  -d '{"name": "   ", "time_zone": "America/Detroit"}'
run "Missing name" 400 -X POST "$URL" -H "$JSON" \
  -d '{"time_zone": "America/Detroit"}'
run "Name is a number" 400 -X POST "$URL" -H "$JSON" \
  -d '{"name": 123, "time_zone": "America/Detroit"}'
run "Name too long" 400 -X POST "$URL" -H "$JSON" \
  -d "{\"name\": \"$(printf 'a%.0s' {1..151})\", \"time_zone\": \"America/Detroit\"}"
run "Description is a number" 400 -X POST "$URL" -H "$JSON" \
  -d '{"name": "Test", "description": 5, "time_zone": "America/Detroit"}'
run "Missing time zone" 400 -X POST "$URL" -H "$JSON" \
  -d '{"name": "Test"}'
run "Invalid time zone" 400 -X POST "$URL" -H "$JSON" \
  -d '{"name": "Test", "time_zone": "Mars/Base"}'
run "No body" 400 -X POST "$URL"
run "Body is a list" 400 -X POST "$URL" -H "$JSON" -d '[1, 2, 3]'
run "Typo URL" 404 "http://localhost:8000/api/organisations/"
run "Wrong method" 405 -X DELETE "$URL"